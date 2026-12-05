# -*- coding: utf-8 -*-
"""子运行终态落库 + 父运行归并 + 复测结论推进（同事务；幂等）。

215 Day5 拆分自 quality_execution_service。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.quality_governance import (
    QualityControl,
    QualityIssue,
    QualityRun,
)
from .clock import _now
from .constants import (
    NOTIFY_POOL_RECIPIENT,
    RUN_ACTIVE_STATUSES,
    RUN_TERMINAL_STATUSES,
    WORKER_ACTOR,
)
from .notifications import create_notification


def _finish_child(
    db: Session, run: QualityRun, status: str, *, now: datetime, summary: dict | None = None,
    reason: str | None = None, error_code: str | None = None, error_message_sanitized: str | None = None,
) -> None:
    if summary is not None:
        run.result_summary = summary
    run.status = status
    run.finished_at = now
    run.updated_at = now
    run.lease_owner = None
    run.lease_expires_at = None
    if reason:
        run.cancelled_reason = reason
    if error_code:
        run.error_code = error_code
    if error_message_sanitized:
        run.error_message_sanitized = error_message_sanitized
    db.flush()


def _aggregate_parent(db: Session, parent_run_id: int | None, *, now: datetime | None = None) -> None:
    """末子运行终态后归并父运行；recheck 父单同事务推进复测结论（幂等）。"""
    if parent_run_id is None:
        return
    now = now or _now()
    parent = db.get(QualityRun, parent_run_id)
    if parent is None or parent.status in RUN_TERMINAL_STATUSES:
        return
    children = db.scalars(
        select(QualityRun).where(QualityRun.parent_run_id == parent.id)
    ).all()
    if not children:
        return
    if any(c.status in RUN_ACTIVE_STATUSES for c in children):
        return  # 还有子任务在途
    statuses = [c.status for c in children]
    data = [(c.result_summary or {}).get("status") for c in children]
    if all(s == "cancelled" for s in statuses):
        parent_status = "cancelled"
    elif all(s == "blocked" for s in statuses):
        parent_status = "blocked"
    elif any(s == "failed" for s in statuses):
        parent_status = "failed" if all(s in ("failed", "blocked", "cancelled") for s in statuses) else "partial"
    else:
        parent_status = "succeeded"
    parent.status = parent_status
    parent.finished_at = now
    parent.updated_at = now
    parent.result_summary = {
        "overall": parent_status,
        "detectors": {
            (c.detector_ref or str(c.detector_id)): {
                "run_id": c.id, "status": c.status, "data_status": d,
                "metric_value": (c.result_summary or {}).get("metric_value"),
                "numerator": (c.result_summary or {}).get("numerator"),
                "denominator": (c.result_summary or {}).get("denominator"),
            }
            for c, d in zip(children, data)
        },
    }
    db.flush()
    if parent.purpose == "recheck" and parent.issue_id:
        summary = dict(parent.result_summary or {})
        if not summary.get("recheck_applied"):
            _apply_recheck_outcome(db, parent, children, now=now)
            parent.result_summary = {**summary, "recheck_applied": True}


def _apply_recheck_outcome(db: Session, parent: QualityRun, children: list[QualityRun], *, now: datetime) -> None:
    """复测结论 → 台账推进（207 §4.4 默认动作；幂等由 recheck_applied 守卫）。"""
    issue = db.get(QualityIssue, parent.issue_id)
    if issue is None:
        return
    control = db.get(QualityControl, parent.control_id)
    data_statuses = [(c.result_summary or {}).get("status") for c in children]
    incomplete = [d for d in data_statuses if d not in ("pass", "fail")]
    fails = [d for d in data_statuses if d == "fail"]
    issue.last_verification_run_id = parent.id

    if incomplete:
        issue.recheck_substatus = "blocked"
        issue.recheck_pass_streak = 0
        issue.recheck_note = "复测不完整（ERROR/BLOCKED/NO_DATA/缺失）：不作为通过或退回依据，待重新完整复测"
        _add_run_event(db, issue, "recheck_blocked", parent, now,
                       reason=issue.recheck_note)
    elif fails:
        issue.recheck_substatus = "failed"
        issue.recheck_pass_streak = 0
        issue.recheck_note = f"自动复测 FAIL（运行 {parent.run_code}），退回整改"
        from_status = issue.status
        if issue.status == "waiting_verify":
            issue.status = "in_progress"
        _bump_issue(issue, WORKER_ACTOR)
        _add_run_event(db, issue, "recheck_failed", parent, now,
                       reason=issue.recheck_note, from_status=from_status, to_status=issue.status)
        create_notification(
            db, issue_id=issue.id, run_id=parent.id,
            recipient=issue.assignee_user_identifier or issue.responsible_person_code or NOTIFY_POOL_RECIPIENT,
            notify_type="recheck_failed",
            payload={"issue_code": issue.issue_code, "run_code": parent.run_code},
            idempotency_key=f"recheck_failed:{parent.id}",
        )
    else:
        issue.recheck_substatus = "passed"
        issue.recheck_pass_streak = (issue.recheck_pass_streak or 0) + 1
        issue.recheck_note = f"自动复测通过（运行 {parent.run_code}），待独立人员确认关闭"
        _bump_issue(issue, WORKER_ACTOR)
        _add_run_event(db, issue, "recheck_passed", parent, now, reason=issue.recheck_note)
        create_notification(
            db, issue_id=issue.id, run_id=parent.id,
            recipient=issue.assignee_user_identifier or issue.responsible_person_code or NOTIFY_POOL_RECIPIENT,
            notify_type="recheck_passed",
            payload={"issue_code": issue.issue_code, "run_code": parent.run_code,
                     "pass_streak": issue.recheck_pass_streak,
                     "required": (control.required_pass_count if control else 1) or 1},
            idempotency_key=f"recheck_passed:{parent.id}",
        )


def _bump_issue(issue: QualityIssue, actor: str) -> None:
    issue.lock_version = (issue.lock_version or 0) + 1
    issue.updated_by = actor
    issue.updated_at = _now()


def _add_run_event(
    db: Session, issue: QualityIssue, event_type: str, run: QualityRun, now: datetime, *,
    reason: str, from_status: str | None = None, to_status: str | None = None,
) -> None:
    from ...models.quality_governance import QualityIssueEvent as _Ev

    db.add(_Ev(
        issue_id=issue.id, event_type=event_type, from_status=from_status, to_status=to_status,
        reason=reason, observation_id=None, actor_user_identifier=WORKER_ACTOR,
        occurred_at=now, correlation_id=f"run:{run.id}",
        after_json={"run_id": run.id, "run_code": run.run_code},
    ))

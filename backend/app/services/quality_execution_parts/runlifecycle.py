# -*- coding: utf-8 -*-
"""运行单创建/领取/心跳/取消/重试（幂等；父+子）。

215 Day5 拆分自 quality_execution_service。
"""

from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.quality_governance import (
    QualityControl,
    QualityControlDetector,
    QualityRun,
)
from .clock import _now
from .constants import RUN_ACTIVE_STATUSES, RUN_TERMINAL_STATUSES, WORKER_ACTOR
from .errors import RunStateError, RunValidationError
from .preflight import preflight_control
from .revision import ensure_revision
from .scope_window import compute_scope_key, control_scope_parts, next_window_at, now_in_window


def _new_run_code() -> str:
    return "QR-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)


def create_run(
    db: Session,
    control: QualityControl,
    *,
    purpose: str = "check",
    trigger_kind: str = "manual",
    requested_by: str | None = None,
    idempotency_key: str | None = None,
    issue_id: int | None = None,
    window_start: date | None = None,
    window_end: date | None = None,
    now: datetime | None = None,
    actor: str = WORKER_ACTOR,
) -> dict[str, Any]:
    """创建父运行单 + 每检测器一个子运行。

    返回 {"run": QualityRun, "status": str, "blocked_reasons": [..],
           "manual_required": bool, "next_window_at": iso|None, "duplicate": bool}
    幂等：同 (control_id, idempotency_key) 已有运行单 → duplicate=True 返回原单。
    """
    now = now or _now()
    if purpose not in ("check", "recheck"):
        raise RunValidationError(f"非法 purpose: {purpose}")
    if control.lifecycle_status != "active":
        raise RunStateError(f"清单未激活（{control.lifecycle_status}）")

    if idempotency_key:
        existing = db.scalar(
            select(QualityRun).where(
                QualityRun.control_id == control.id,
                QualityRun.idempotency_key == idempotency_key,
                QualityRun.parent_run_id.is_(None),
            )
        )
        if existing is not None:
            return {
                "run": existing, "status": existing.status, "blocked_reasons": [],
                "manual_required": False, "next_window_at": None, "duplicate": True,
            }

    report = preflight_control(db, control, now=now)
    if report.manual_required and not report.executable:
        return {
            "run": None, "status": "manual_required", "blocked_reasons": report.blocked_reasons,
            "manual_required": True, "next_window_at": None, "duplicate": False,
        }

    revision = ensure_revision(db, control, actor=actor)
    executable_detectors = [d for d in report.detectors if d["executable"]]
    blocked_infos = [d for d in report.detectors if not d["executable"]]

    if not executable_detectors:
        # 全部检测器不可执行：落 blocked 运行单留证（不虚报排队）
        parent = QualityRun(
            run_code=_new_run_code(), control_id=control.id, revision_id=revision.id,
            issue_id=issue_id, purpose=purpose, trigger_kind=trigger_kind,
            requested_by=requested_by or actor, status="blocked",
            scope_key=report.scope_summary["scope_key"],
            scope_json=report.scope_summary, system_code=control.primary_system_code,
            source_code=control.source_code, object_key=control.object_key,
            window_start=window_start, window_end=window_end, scheduled_for=now,
            error_code="PREFLIGHT_BLOCKED",
            error_message_sanitized="; ".join(report.blocked_reasons)[:500] or "preflight blocked",
            budget_json=_default_budget(), created_by=actor,
        )
        db.add(parent)
        db.flush()
        return {
            "run": parent, "status": "blocked", "blocked_reasons": report.blocked_reasons,
            "manual_required": False, "next_window_at": None, "duplicate": False,
        }

    in_window = now_in_window(control, now)
    nxt = next_window_at(control, now)
    parent_status = "queued" if in_window else "waiting_window"
    parent = QualityRun(
        run_code=_new_run_code(), control_id=control.id, revision_id=revision.id,
        issue_id=issue_id, purpose=purpose, trigger_kind=trigger_kind,
        requested_by=requested_by or actor, status=parent_status,
        scope_key=report.scope_summary["scope_key"], scope_json=report.scope_summary,
        system_code=control.primary_system_code, source_code=control.source_code,
        object_key=control.object_key, window_start=window_start, window_end=window_end,
        scheduled_for=now, next_window_at=None if in_window else nxt,
        max_attempts=settings.quality_execution_max_attempts,
        idempotency_key=idempotency_key, budget_json=_default_budget(), created_by=actor,
    )
    db.add(parent)
    db.flush()
    for info in executable_detectors:
        det = db.get(QualityControlDetector, info["detector_id"])
        scope_parts = control_scope_parts(control, det)
        child = QualityRun(
            run_code=_new_run_code() + "-d", control_id=control.id, revision_id=revision.id,
            parent_run_id=parent.id, issue_id=issue_id, purpose=purpose,
            trigger_kind=trigger_kind, requested_by=requested_by or actor,
            status=parent_status, detector_id=det.id, detector_kind=det.detector_kind,
            detector_ref=det.detector_ref, scope_key=compute_scope_key(scope_parts),
            scope_json=scope_parts, system_code=control.primary_system_code,
            source_code=info.get("source_code") or control.source_code,
            object_key=control.object_key, window_start=window_start, window_end=window_end,
            scheduled_for=now, next_window_at=None if in_window else nxt,
            max_attempts=settings.quality_execution_max_attempts,
            idempotency_key=(f"{idempotency_key}:d{info['detector_id']}" if idempotency_key else None),
            budget_json=_default_budget(), created_by=actor,
        )
        db.add(child)
    for info in blocked_infos:
        det = db.get(QualityControlDetector, info["detector_id"])
        child = QualityRun(
            run_code=_new_run_code() + "-d", control_id=control.id, revision_id=revision.id,
            parent_run_id=parent.id, issue_id=issue_id, purpose=purpose,
            trigger_kind=trigger_kind, requested_by=requested_by or actor,
            status="blocked", detector_id=det.id, detector_kind=det.detector_kind,
            detector_ref=det.detector_ref, scope_key=compute_scope_key(control_scope_parts(control, det)),
            scope_json=control_scope_parts(control, det),
            system_code=control.primary_system_code, source_code=control.source_code,
            object_key=control.object_key, window_start=window_start, window_end=window_end,
            scheduled_for=now, error_code="DETECTOR_BLOCKED",
            error_message_sanitized=(info.get("blocked_reason") or "")[:500],
            finished_at=now, budget_json=_default_budget(), created_by=actor,
        )
        db.add(child)
    return {
        "run": parent, "status": parent_status, "blocked_reasons": [],
        "manual_required": False,
        "next_window_at": None if in_window else (nxt.isoformat() if nxt else None),
        "duplicate": False,
    }


def _default_budget() -> dict[str, Any]:
    return {
        "sql_timeout_s": settings.quality_run_sql_timeout_s,
        "sample_limit": settings.quality_sample_limit,
        "max_rows": 1000,
        "source_concurrency": 1,
    }


# ─────────────────────────────────────────────────────────────────────────
# 领取 / 心跳 / 围栏（短事务；两 worker 不重复执行）
# ─────────────────────────────────────────────────────────────────────────

def claim_next_run(
    db: Session, worker_id: str, *, now: datetime | None = None, lease_seconds: int | None = None,
) -> QualityRun | None:
    """乐观领取一个子运行（rowcount 守卫，跨方言可用）。

    候选：queued；waiting_window 已到窗；running 且租约过期（接管 attempt+1）。
    """
    now = now or _now()
    lease_seconds = lease_seconds or settings.quality_execution_lease_seconds
    lease_until = now + timedelta(seconds=lease_seconds)
    candidates = db.scalars(
        select(QualityRun)
        .where(
            QualityRun.parent_run_id.isnot(None),
            QualityRun.status.in_(("queued", "waiting_window", "running")),
        )
        .order_by(QualityRun.scheduled_for.asc().nulls_first(), QualityRun.id.asc())
        .limit(20)
    ).all()
    for run in candidates:
        if run.status == "queued":
            guard = (QualityRun.id == run.id) & (QualityRun.status == "queued")
        elif run.status == "waiting_window":
            if run.next_window_at and run.next_window_at.replace(tzinfo=timezone.utc) > now:
                continue
            guard = (QualityRun.id == run.id) & (QualityRun.status == "waiting_window")
        else:  # running → 租约过期接管
            expires = run.lease_expires_at
            if expires is not None and expires.replace(tzinfo=timezone.utc) > now:
                continue
            guard = (
                (QualityRun.id == run.id)
                & (QualityRun.status == "running")
                & ((QualityRun.lease_expires_at.is_(None)) | (QualityRun.lease_expires_at <= now))
            )
        result = db.execute(
            update(QualityRun)
            .where(guard)
            .values(
                status="running", lease_owner=worker_id, lease_expires_at=lease_until,
                attempt=run.attempt + 1, heartbeat_at=now,
                started_at=run.started_at or now, updated_at=now,
            )
        )
        if result.rowcount == 1:
            db.commit()
            db.expire(run)
            return db.get(QualityRun, run.id)
    return None


def heartbeat_run(db: Session, run_id: int, worker_id: str, *, now: datetime | None = None) -> bool:
    now = now or _now()
    result = db.execute(
        update(QualityRun)
        .where(
            QualityRun.id == run_id, QualityRun.status == "running", QualityRun.lease_owner == worker_id
        )
        .values(heartbeat_at=now, updated_at=now)
    )
    db.commit()
    return result.rowcount == 1


# ─────────────────────────────────────────────────────────────────────────
# 取消 / 重试
# ─────────────────────────────────────────────────────────────────────────

def cancel_run(
    db: Session, run: QualityRun, *, expected_lock_version: int, reason: str, actor: str,
) -> QualityRun:
    if run.lock_version != expected_lock_version:
        raise RunStateError(
            f"lock_version 冲突：期望 {expected_lock_version}，实际 {run.lock_version}"
        )
    if run.status in RUN_TERMINAL_STATUSES:
        raise RunStateError(f"运行单已终态（{run.status}）不能取消")
    run.cancel_requested = "true"
    run.lock_version += 1
    run.updated_by = actor
    run.updated_at = _now()
    # queued/waiting_window 直接取消；running 协作取消（worker 下一检查点生效）
    if run.status in ("queued", "waiting_window"):
        run.status = "cancelled"
        run.cancelled_reason = reason
        run.finished_at = _now()
        if run.parent_run_id is None:
            for child in db.scalars(
                select(QualityRun).where(QualityRun.parent_run_id == run.id)
            ).all():
                if child.status in RUN_ACTIVE_STATUSES:
                    child.status = "cancelled"
                    child.cancelled_reason = reason
                    child.finished_at = _now()
                    child.lock_version += 1
    else:
        run.cancelled_reason = reason
    db.flush()
    return run


def retry_run(
    db: Session, run: QualityRun, *, actor: str, reason: str | None = None,
) -> QualityRun:
    """终态 failed/blocked/partial 运行 → 关联重试（新父单，同目的/范围/版本策略）。"""
    if run.status not in ("failed", "blocked", "partial", "cancelled"):
        raise RunStateError(f"状态 {run.status} 不需要重试")
    control = db.get(QualityControl, run.control_id)
    if control is None:
        raise RunStateError("清单不存在")
    # 重试须重新过窗口/预算/预检（create_run 内建）
    result = create_run(
        db, control, purpose=run.purpose, trigger_kind="manual", requested_by=actor,
        idempotency_key=f"retry:{run.id}:{secrets.token_hex(3)}", issue_id=run.issue_id,
        window_start=run.window_start, window_end=run.window_end, actor=actor,
    )
    new_run = result["run"]
    if new_run is not None and result.get("status") != "manual_required":
        new_run.result_summary = {"retried_from": run.id, "retry_reason": reason}
    return new_run

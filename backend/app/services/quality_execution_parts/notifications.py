# -*- coding: utf-8 -*-
"""站内通知（幂等；不外发）。

215 Day5 拆分自 quality_execution_service。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.quality_governance import QualityIssue, QualityNotification
from .. import quality_governance_service as qgs
from .clock import _now
from .constants import NOTIFY_POOL_RECIPIENT


def create_notification(
    db: Session, *, issue_id: int | None, run_id: int | None, recipient: str, notify_type: str,
    payload: dict[str, Any] | None, idempotency_key: str,
) -> QualityNotification | None:
    existing = db.scalar(
        select(QualityNotification).where(QualityNotification.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return None
    row = QualityNotification(
        issue_id=issue_id, run_id=run_id, recipient=recipient or NOTIFY_POOL_RECIPIENT,
        notify_type=notify_type, idempotency_key=idempotency_key, payload=payload,
    )
    db.add(row)
    db.flush()
    return row


def scan_due_notifications(
    db: Session, *, today: date | None = None,
) -> dict[str, int]:
    """临期/逾期/厂商逾期提醒扫描（幂等键含日期 → 每日每类每单至多 1 条）。"""
    today = today or _now().date()
    advance = settings.quality_notify_advance_days
    escalate_after = settings.quality_notify_escalate_after_days
    created = {"remind_due": 0, "overdue": 0, "escalate": 0, "vendor_overdue": 0}
    issues = db.scalars(
        select(QualityIssue).where(
            QualityIssue.archived_at.is_(None),
            QualityIssue.status.notin_(qgs.ISSUE_TERMINAL_STATUSES),
        )
    ).all()
    for issue in issues:
        recipient = issue.assignee_user_identifier or issue.responsible_person_code or NOTIFY_POOL_RECIPIENT
        if issue.due_at and not _is_overdue(issue, today):
            if (issue.due_at - today).days <= advance:
                if create_notification(
                    db, issue_id=issue.id, run_id=None, recipient=recipient,
                    notify_type="remind_due",
                    payload={"issue_code": issue.issue_code, "due_at": issue.due_at.isoformat()},
                    idempotency_key=f"remind_due:{issue.id}:{today.isoformat()}",
                ):
                    created["remind_due"] += 1
        if _is_overdue(issue, today):
            if create_notification(
                db, issue_id=issue.id, run_id=None, recipient=recipient,
                notify_type="overdue",
                payload={"issue_code": issue.issue_code, "due_at": issue.due_at.isoformat()},
                idempotency_key=f"overdue:{issue.id}:{today.isoformat()}",
            ):
                created["overdue"] += 1
            overdue_days = (today - issue.due_at).days
            if overdue_days > escalate_after:
                issue.escalation_level = 1
                if create_notification(
                    db, issue_id=issue.id, run_id=None,
                    recipient=issue.supervisor_user_identifier or NOTIFY_POOL_RECIPIENT,
                    notify_type="escalate",
                    payload={"issue_code": issue.issue_code, "overdue_days": overdue_days},
                    idempotency_key=f"escalate:{issue.id}:{today.isoformat()}",
                ):
                    created["escalate"] += 1
        if (
            issue.status == "waiting_external"
            and issue.vendor_promised_at
            and issue.vendor_promised_at < today
        ):
            if create_notification(
                db, issue_id=issue.id, run_id=None, recipient=recipient,
                notify_type="vendor_overdue",
                payload={"issue_code": issue.issue_code,
                         "vendor_promised_at": issue.vendor_promised_at.isoformat()},
                idempotency_key=f"vendor_overdue:{issue.id}:{today.isoformat()}",
            ):
                created["vendor_overdue"] += 1
    db.flush()
    return created


def _is_overdue(issue: QualityIssue, today: date) -> bool:
    return bool(
        issue.due_at and issue.due_at < today
        and issue.status not in qgs.ISSUE_TERMINAL_STATUSES
    )

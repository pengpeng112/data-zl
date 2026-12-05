# -*- coding: utf-8 -*-
"""调度入队（错过窗口只补一个安全任务；禁止历史洪峰）。

215 Day5 拆分自 quality_execution_service；inline 演示编排留在门面
（依赖门面 execute_claimed_run，避免 parts→门面循环导入）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.quality_governance import QualityControl, QualityRun
from .clock import _now
from .runlifecycle import create_run
from .scope_window import now_in_window


def enqueue_due_scheduled_runs(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    now = now or _now()
    stats = {"controls_scanned": 0, "runs_enqueued": 0, "blocked": 0, "errors": 0}
    controls = db.scalars(
        select(QualityControl).where(
            QualityControl.schedule_enabled == "true",
            QualityControl.lifecycle_status == "active",
        )
    ).all()
    for control in controls:
        stats["controls_scanned"] += 1
        if control.next_run_at is not None:
            nxt = control.next_run_at
            if nxt.replace(tzinfo=timezone.utc) > now:
                continue
        slot = (control.next_run_at or now).replace(minute=0, second=0, microsecond=0)
        try:
            result = create_run(
                db, control, purpose="check", trigger_kind="schedule",
                requested_by="system:scheduler",
                idempotency_key=f"schedule:{control.control_code}:{slot.strftime('%Y%m%d%H')}",
                now=now, actor="system:scheduler",
            )
            if result.get("status") in ("queued", "waiting_window"):
                stats["runs_enqueued"] += 1
            elif result.get("status") == "blocked":
                stats["blocked"] += 1
        except Exception:
            stats["errors"] += 1
        # 无论结果：推进 next_run_at 到未来（错过窗口只补一个安全任务）
        control.next_run_at = _next_cron_fire(control, now)
        control.updated_at = now
    db.flush()
    return stats


def _next_cron_fire(control: QualityControl, now: datetime) -> datetime | None:
    expr = (control.schedule_expr or "").strip()
    if not expr:
        return now + timedelta(hours=24)
    try:
        from apscheduler.triggers.cron import CronTrigger

        tz = control.timezone or settings.scheduler_timezone
        try:
            trigger = CronTrigger.from_crontab(expr, timezone=tz)
        except Exception:
            trigger = CronTrigger.from_crontab(expr)
        nxt = trigger.get_next_fire_time(None, now)
        if nxt is None:
            return now + timedelta(hours=24)
        return nxt if nxt.tzinfo else nxt.replace(tzinfo=timezone.utc)
    except Exception:
        return now + timedelta(hours=24)


def promote_waiting_runs(db: Session, *, now: datetime | None = None) -> int:
    """到窗的 waiting_window 运行单 → queued（父与子一起）。"""
    now = now or _now()
    promoted = 0
    rows = db.scalars(
        select(QualityRun).where(QualityRun.status == "waiting_window")
    ).all()
    for run in rows:
        nxt = run.next_window_at
        if nxt is not None and nxt.replace(tzinfo=timezone.utc) > now:
            continue
        control = db.get(QualityControl, run.control_id)
        if control is not None and not now_in_window(control, now):
            continue
        run.status = "queued"
        run.next_window_at = None
        run.updated_at = now
        promoted += 1
    db.flush()
    return promoted

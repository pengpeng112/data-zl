# -*- coding: utf-8 -*-
"""identity_sync_parts.foundation：锁/熔断器/脱敏/哈希基础件（215 Day5 拆分自 identity_sync_orchestrator）。

实现自 identity_sync_orchestrator 机械抽取（方法体零改动）；门面全量重导出。
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.identity_sync import (
    IdentityDistributedLock,
    IdentityCircuitBreaker,
)
from ...services.identity_time import (
    as_aware as _as_aware,
)

logger = logging.getLogger(__name__)


SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"


def _now() -> datetime:
    return datetime.now(timezone.utc)

def _now_shanghai() -> datetime:
    return datetime.now(SHANGHAI_TZ)

def _mask_emp_no(emp_no: str) -> str:
    if not emp_no:
        return "***"
    if len(emp_no) <= 4:
        return "*" * len(emp_no)
    return emp_no[:2] + "*" * (len(emp_no) - 4) + emp_no[-2:]

def _strip_sensitive(data: dict) -> dict:
    return {k: v for k, v in data.items() if str(k).upper() not in SENSITIVE_FIELDS}

def _action_hash(actions: list[dict]) -> str:
    raw = "|".join(f"{a.get('target_system')}:{a.get('action_type')}:{a.get('target_table')}" for a in actions)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]

def acquire_lock(db: Session, lock_key: str, holder: str, timeout_s: int) -> bool:
    """QA ST-010：SELECT ... FOR UPDATE 行锁化，消除过期锁接管的并发双跑窗口；
    并发 INSERT 撞唯一键时按未获锁处理（fail-closed）而非抛未捕获异常。"""
    from sqlalchemy.exc import IntegrityError

    now = _now()
    existing = db.scalar(
        select(IdentityDistributedLock)
        .where(IdentityDistributedLock.lock_key == lock_key)
        .with_for_update()
    )
    if existing:
        expires_at = _as_aware(existing.expires_at)
        if existing.released_at is None and expires_at and expires_at > now:
            return False
        existing.lock_holder = holder
        existing.acquired_at = now
        existing.expires_at = now + timedelta(seconds=timeout_s)
        existing.released_at = None
        db.flush()
        return True
    db.add(IdentityDistributedLock(
        lock_key=lock_key,
        lock_holder=holder,
        acquired_at=now,
        expires_at=now + timedelta(seconds=timeout_s),
    ))
    try:
        db.flush()
    except IntegrityError:
        # 并发方已插入同一 lock_key：本方未获锁，回滚该插入并拒绝执行。
        db.rollback()
        return False
    return True

def release_lock(db: Session, lock_key: str) -> None:
    existing = db.scalar(
        select(IdentityDistributedLock).where(IdentityDistributedLock.lock_key == lock_key)
    )
    if existing:
        existing.released_at = _now()
        db.flush()

def check_circuit_breaker(db: Session, breaker_key: str) -> dict[str, Any]:
    cb = db.scalar(
        select(IdentityCircuitBreaker).where(IdentityCircuitBreaker.breaker_key == breaker_key)
    )
    if cb is None:
        return {"open": False, "consecutive_failures": 0}
    return {
        "open": bool(cb.is_open),
        "consecutive_failures": cb.consecutive_failures or 0,
        "last_failure_at": cb.last_failure_at.isoformat() if cb.last_failure_at else None,
    }

def record_success(db: Session, breaker_key: str) -> None:
    cb = db.scalar(
        select(IdentityCircuitBreaker).where(IdentityCircuitBreaker.breaker_key == breaker_key)
    )
    if cb is None:
        cb = IdentityCircuitBreaker(breaker_key=breaker_key, threshold=settings.identity_cb_consecutive_failure_limit)
        db.add(cb)
    cb.consecutive_failures = 0
    cb.is_open = False
    cb.last_success_at = _now()
    cb.updated_at = _now()
    db.flush()

def record_failure(db: Session, breaker_key: str) -> bool:
    """Record failure. Returns True if circuit is now open."""
    cb = db.scalar(
        select(IdentityCircuitBreaker).where(IdentityCircuitBreaker.breaker_key == breaker_key)
    )
    if cb is None:
        cb = IdentityCircuitBreaker(breaker_key=breaker_key, threshold=settings.identity_cb_consecutive_failure_limit)
        db.add(cb)
    cb.consecutive_failures = (cb.consecutive_failures or 0) + 1
    cb.last_failure_at = _now()
    cb.updated_at = _now()
    if cb.consecutive_failures >= (cb.threshold or settings.identity_cb_consecutive_failure_limit):
        cb.is_open = True
        cb.opened_at = _now()
        db.flush()
        return True
    db.flush()
    return False

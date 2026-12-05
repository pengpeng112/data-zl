# -*- coding: utf-8 -*-
"""identity_sync_parts.account_state：账号状态动作处理（决策/尝试留证/证据）215 Day5 拆分。

实现自 identity_sync_orchestrator 机械抽取（方法体零改动）；门面全量重导出。
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.identity_sync import (
    IdentityManagedRelation,
    IdentityAccountStateAttempt,
)
from ...services.identity_hmac import (
    compute_account_fingerprint,
)
from ...services.identity_sync_status import error_code_masked
from ...services.identity_sync_action_gate import (
    dispatch_identity_state_action,
    person_is_protected,
    IdentityWindowBudget,
)

from .foundation import _now

logger = logging.getLogger(__name__)



SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"


def _record_state_attempt(
    db: Session,
    *,
    run_id: str,
    batch_id: str,
    decision_id: int | None,
    person_code: str,
    target_system: str,
    fingerprint: str,
    action: str,
    desired_state: str,
    transition_seq: int,
    rule_version: str,
) -> IdentityAccountStateAttempt:
    """Idempotent upsert of one target attempt row (identity = fingerprint +
    action + transition_seq + rule_version; same transition replays the row)."""
    existing = db.scalar(
        select(IdentityAccountStateAttempt).where(
            IdentityAccountStateAttempt.target_account_fingerprint == fingerprint,
            IdentityAccountStateAttempt.action == action,
            IdentityAccountStateAttempt.transition_seq == transition_seq,
            IdentityAccountStateAttempt.rule_version == rule_version,
        )
    )
    if existing is not None:
        existing.run_id = run_id
        existing.batch_id = batch_id
        existing.decision_id = decision_id
        existing.desired_state = desired_state
        return existing
    row = IdentityAccountStateAttempt(
        run_id=run_id,
        batch_id=batch_id,
        decision_id=decision_id,
        person_code=person_code,
        target_system=target_system,
        target_account_fingerprint=fingerprint,
        action=action,
        desired_state=desired_state,
        transition_seq=transition_seq,
        rule_version=rule_version,
        status="planned",
    )
    db.add(row)
    db.flush()
    return row

def _latest_executed_disable_at(
    db: Session, person_code: str, target_system: str
) -> str | None:
    """本规则最近一次 executed disable 的时间（恢复归因基准；无证据→None）。"""
    row = db.scalar(
        select(IdentityAccountStateAttempt).where(
            IdentityAccountStateAttempt.person_code == person_code,
            IdentityAccountStateAttempt.target_system == target_system,
            IdentityAccountStateAttempt.action == "disable",
            IdentityAccountStateAttempt.status == "executed",
        ).order_by(IdentityAccountStateAttempt.id.desc())
    )
    if row is None or row.executed_at is None:
        return None
    return row.executed_at.isoformat()

def _origin_disable_evidence(
    db: Session, person_code: str, target_system: str, fingerprint: str, rule_version: str
) -> dict[str, Any] | None:
    """P0-4/§13.3：恢复引用的本规则前一 executed 停用证据。

    必须来自持久 attempt（含目标 raw 时间，停用回读时写入 attribution_
    evidence）；平台 executed_at 只作审计展示，绝不参与归因比较。
    """
    row = db.scalar(
        select(IdentityAccountStateAttempt).where(
            IdentityAccountStateAttempt.person_code == person_code,
            IdentityAccountStateAttempt.target_system == target_system,
            IdentityAccountStateAttempt.target_account_fingerprint == fingerprint,
            IdentityAccountStateAttempt.action == "disable",
            IdentityAccountStateAttempt.status == "executed",
            IdentityAccountStateAttempt.rule_version == rule_version,
        ).order_by(IdentityAccountStateAttempt.id.desc())
    )
    if row is None:
        return None
    evidence = row.attribution_evidence or {}
    return {
        "attempt_id": row.id,
        "target_raw_time": evidence.get("target_raw_time"),
        "target_account_fingerprint": fingerprint,
        "rule_version": rule_version,
        "approval_ref": evidence.get("approval_ref"),
    }

def _process_account_state_person(
    db: Session,
    entry: dict,
    run_id: str,
    *,
    window: IdentityWindowBudget | None = None,
) -> dict[str, Any]:
    """186 v1.10 I3：一个人的双目标启停（经唯一 dispatch；P0-8/P0-11）。

    - 四类动作只经 dispatch_identity_state_action（执行器注册/用途绑定/
      批准范围/预算/保护全门禁），不再直接 import bridge。
    - P0-8：target_missing 单独分类，不进 done_targets，保留下一夜重试；
      success+target_missing/blocked/failed → partial，不记全成功。
    - P0-4：停用成功持久化目标 raw 时间；恢复引用 origin_disable 证据。
    """
    person_code = entry["person_code"]
    action = entry["action"]
    transition_seq = entry["transition_seq"]
    rule_version = entry["rule_version"]
    decision_id = entry["decision_id"]
    batch_id = f"NTL-{run_id}-AS{uuid.uuid4().hex[:8]}"

    fp_jhemr = compute_account_fingerprint(person_code, "JHEMR", settings.identity_hmac_key_ref)
    fp_cdms = compute_account_fingerprint(person_code, "CDMS", settings.identity_hmac_key_ref)

    # 执行前再次检查保护（§4.6.4-9：不仅选人时检查；HMAC 候选法）。
    protected_now, _hits = person_is_protected(db, person_code)
    if protected_now:
        return {"status": "skipped", "reason": "protected_at_execution", "targets": {}}

    approval_ref = (settings.identity_phase_d_approval_version or "").strip()
    results: dict[str, str] = {}
    reasons: dict[str, str | None] = {}
    done_targets = set(entry.get("done_targets") or [])

    for target_system, fingerprint in (("JHEMR", fp_jhemr), ("CDMS", fp_cdms)):
        if target_system in done_targets:
            # 当前转换序内已达标（executed / already_desired）的目标不重复写。
            results[target_system] = "already_desired"
            reasons[target_system] = "already_desired"
            continue
        attempt = _record_state_attempt(
            db,
            run_id=run_id,
            batch_id=batch_id,
            decision_id=decision_id,
            person_code=person_code,
            target_system=target_system,
            fingerprint=fingerprint,
            action=action,
            desired_state=entry["desired_state"],
            transition_seq=transition_seq,
            rule_version=rule_version,
        )
        origin_disable = None
        if action == "enable":
            origin_disable = _origin_disable_evidence(db, person_code, target_system, fingerprint, rule_version)
            if origin_disable is not None:
                attempt.origin_disable_attempt_id = origin_disable["attempt_id"]

        outcome = dispatch_identity_state_action(
            db,
            target_system=target_system,
            action=action,
            person_code=person_code,
            run_id=run_id,
            approval_ref=approval_ref,
            origin_disable=origin_disable,
            window=window,
        )

        status = outcome.get("status")
        gate_info = outcome.get("gate") or {}
        raw_time = outcome.get("locked_time_raw", outcome.get("changed_at_raw"))
        attempt.after_state = str(
            outcome.get("account_status", outcome.get("after_state", "")) or ""
        ) or None
        attempt.attribution_evidence = {
            "reason": outcome.get("reason"),
            "lock_attribution": outcome.get("lock_attribution"),
            "rows_affected": outcome.get("rows_affected"),
            "target_raw_time": raw_time,
            "approval_ref": approval_ref or None,
            "gate_reason": gate_info.get("reason") if gate_info else None,
        }
        attempt.executed_at = _now()
        if status == "success":
            attempt.status = "executed"
            attempt.reason_code = None
            attempt.lock_attribution = "not_applicable" if action == "disable" else "by_this_rule"
            results[target_system] = "success"
        elif status == "skipped":
            attempt.status = "skipped"
            attempt.reason_code = outcome.get("reason") or "already_desired"
            results[target_system] = "already_desired"
        elif status == "missing_target":
            # P0-8：目标缺失≠幂等完成；保留待补偿，下一夜/目标出现后重试。
            attempt.status = "skipped"
            attempt.reason_code = "target_missing"
            results[target_system] = "target_missing"
        elif status == "blocked":
            attempt.status = "blocked"
            attempt.reason_code = outcome.get("reason") or "blocked"
            attempt.lock_attribution = outcome.get("lock_attribution") or "manual_or_unknown"
            results[target_system] = "blocked"
        else:
            attempt.status = "failed" if status == "failed" else "pending_reconcile"
            attempt.error_class = "target_write" if status == "failed" else "commit_unknown"
            attempt.error_code_masked = error_code_masked(outcome.get("error"))
            results[target_system] = attempt.status
        reasons[target_system] = attempt.reason_code
        db.flush()

    statuses = set(results.values())
    if not statuses:
        overall = "failed"
    elif statuses <= {"success", "already_desired"}:
        overall = "success"
    elif "success" in statuses:
        # 一目标成功、另一目标失败/未决/被保护/缺失 → 部分成功，绝不记全成功。
        overall = "partial"
    elif statuses <= {"already_desired", "target_missing"}:
        # 两目标均缺失：零创建、可见原因（blocked 语义，不算 success）。
        overall = "blocked"
    elif statuses <= {"blocked"}:
        overall = "blocked"
    elif statuses <= {"already_desired"}:
        overall = "already_desired"
    else:
        overall = "failed"

    # 托管关系状态随动（保持既有 managed 语义：恢复不回退建号）。
    if action == "disable":
        for target_system, fingerprint in (("JHEMR", fp_jhemr), ("CDMS", fp_cdms)):
            if results.get(target_system) != "success":
                continue
            managed = db.scalar(
                select(IdentityManagedRelation).where(
                    IdentityManagedRelation.target_system == target_system,
                    IdentityManagedRelation.account_fingerprint == fingerprint,
                )
            )
            if managed is not None:
                managed.status = "deactivated"
    else:
        for target_system, fingerprint in (("JHEMR", fp_jhemr), ("CDMS", fp_cdms)):
            if results.get(target_system) != "success":
                continue
            managed = db.scalar(
                select(IdentityManagedRelation).where(
                    IdentityManagedRelation.target_system == target_system,
                    IdentityManagedRelation.account_fingerprint == fingerprint,
                    IdentityManagedRelation.status == "deactivated",
                )
            )
            if managed is not None:
                managed.status = "active"

    return {"status": overall, "targets": results, "reasons": reasons}

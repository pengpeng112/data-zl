# -*- coding: utf-8 -*-
"""identity_sync_parts.candidate_actions：候选个体执行/停用执行/验证批/写门禁（215 Day5 拆分）。

被门面 patch 靶点（_apply_cdms_target/_apply_jhemr_target/_readback_*/_fetch_jhemr_existing_emp_nos）在本文件内一律经函数内延迟导入（``from ..identity_sync_orchestrator import X``）调用：调用时解析门面命名空间，测试对门面的字符串 patch 对新调用链生效。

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
    IdentitySyncBatch,
    IdentitySyncAction,
    IdentityRoleMapping,
    IdentityManagedRelation,
    IdentitySchedulerRun,
)
from ...services.identity_hmac import (
    compute_account_fingerprint,
)
from ...services.identity_sync_audit import _person_trace
from ...services.identity_sync_status import error_code_masked, short_fingerprint
from ...services.identity_sync_action_gate import (
    dispatch_identity_state_action,
)

from .candidates import select_nightly_candidates
from .foundation import _now, check_circuit_breaker

logger = logging.getLogger(__name__)



SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"


def _process_deactivate_candidate(db: Session, candidate: dict, run_id: str) -> dict[str, Any]:
    """Lock the matching JHEMR login when HIS has disabled the employee."""
    emp_no = candidate["emp_no"]
    fp_jhemr = compute_account_fingerprint(emp_no, "JHEMR", settings.identity_hmac_key_ref)
    batch_id = f"NTL-{run_id}-L{uuid.uuid4().hex[:8]}"
    batch = IdentitySyncBatch(
        batch_id=batch_id,
        batch_type="nightly",
        scheduler_run_id=run_id,
        emp_no_masked=None,
        account_fingerprint=fp_jhemr,
        person_classification=candidate.get("classification"),
        status="applying",
        template_version=TEMPLATE_VERSION,
        idempotency_key=f"{batch_id}:{fp_jhemr}:lock",
        started_at=_now(),
    )
    db.add(batch)
    db.flush()
    action = IdentitySyncAction(
        batch_id=batch_id,
        action_seq=1,
        target_system="JHEMR",
        action_type="account_lock",
        target_table="jhemr.users",
        emp_no_masked=emp_no,
        account_fingerprint=fp_jhemr,
        params_summary={
            "run_id": run_id,
            "subtask": "main_account_sync",
            "action": "jhemr_account_lock",
            **{key: value for key, value in _person_trace(db, emp_no).items() if value},
        },
        subtask_code="main_account_sync",
        status="planned",
    )
    db.add(action)
    db.flush()

    # P0-11：旧 employee-only JHEMR 停用路径同样经唯一 dispatch（执行器
    # 注册/用途绑定/范围/预算/保护全门禁）；不再直接 import bridge。
    result = dispatch_identity_state_action(
        db,
        target_system="JHEMR",
        action="disable",
        person_code=emp_no,
        run_id=run_id,
    )
    status = result.get("status")
    if status == "success":
        action.status = "executed"
        action.rows_affected = int(result.get("rows_affected") or 1)
        batch.status = "success"
        batch.jhemr_status = "success"
        managed = db.scalar(
            select(IdentityManagedRelation).where(
                IdentityManagedRelation.target_system == "JHEMR",
                IdentityManagedRelation.account_fingerprint == fp_jhemr,
            )
        )
        if managed is not None:
            managed.status = "deactivated"
    elif status == "skipped":
        action.status = "skipped"
        action.reason_code = result.get("reason") or "already_locked"
        batch.status = "skipped"
        batch.jhemr_status = "skipped"
    elif status == "missing_target":
        action.status = "skipped"
        action.reason_code = "no_target_user"
        batch.status = "skipped"
        batch.jhemr_status = "skipped"
    elif status == "blocked":
        # 门禁阻断（run mode/执行器/范围等）：平台侧如实记录，零目标连接。
        action.status = "skipped"
        action.reason_code = result.get("reason") or "blocked_gates"
        batch.status = "skipped"
        batch.jhemr_status = "skipped"
    else:
        action.status = "failed"
        action.error_class = "target_write"
        action.error_code_masked = error_code_masked(result.get("error"))
        batch.status = "failed"
        batch.jhemr_status = "failed"
    action.executed_at = _now()
    batch.finished_at = _now()
    db.flush()
    if status == "success":
        return {"status": "success"}
    if status in {"skipped", "missing_target", "blocked"}:
        return {"status": "skipped", "reason": result.get("reason") or status}
    return {"status": "failed", "error": result.get("error")}

def _process_single_candidate(db: Session, candidate: dict, run_id: str, max_retries: int | None = None, reconcile_existing: bool = False) -> dict[str, Any]:
    # 调用时从门面命名空间解析 patch 靶点（测试对门面的字符串 patch 生效）
    from ..identity_sync_orchestrator import (
        _apply_cdms_target,
        _apply_jhemr_target,
        _readback_cdms_target,
        _readback_jhemr_target,
    )
    """Process one candidate against both targets independently.

    Each target (CDMS, JHEMR) is an independent transaction.
    One target failure does not affect the other.
    Retries up to max_retries on transient failures (plan 107 section 3).
    """
    if max_retries is None:
        max_retries = settings.identity_nightly_max_retries
    emp_no = candidate["emp_no"]
    classification = candidate["classification"]
    dept_codes = candidate["dept_codes"]

    # Compute HMAC fingerprints. Fail closed: if the HMAC key is unavailable
    # the whole run must stop (never fall back to unsalted hashes — staff
    # numbers are low-entropy and enumerable).
    fp_cdms = compute_account_fingerprint(emp_no, "CDMS", settings.identity_hmac_key_ref)
    fp_jhemr = compute_account_fingerprint(emp_no, "JHEMR", settings.identity_hmac_key_ref)

    # Check idempotency - skip if already managed
    existing_cdms = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.target_system == "CDMS",
            IdentityManagedRelation.account_fingerprint == fp_cdms,
            IdentityManagedRelation.status == "active",
        )
    )
    existing_jhemr = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.target_system == "JHEMR",
            IdentityManagedRelation.account_fingerprint == fp_jhemr,
            IdentityManagedRelation.status == "active",
        )
    )

    if existing_cdms and existing_jhemr and not reconcile_existing:
        return {"status": "skipped", "reason": "already_managed_both"}

    batch_id = f"NTL-{run_id}-{uuid.uuid4().hex[:8]}"
    batch = IdentitySyncBatch(
        batch_id=batch_id,
        batch_type="nightly",
        scheduler_run_id=run_id,
        # 122: durable identity binding is the target-scoped HMAC only.
        emp_no_masked=None,
        account_fingerprint=fp_cdms,
        person_classification=classification,
        status="applying",
        template_version=TEMPLATE_VERSION,
        idempotency_key=f"{batch_id}:{fp_cdms}",
        started_at=_now(),
    )
    db.add(batch)
    db.flush()

    cdms_ok = bool(existing_cdms)
    jhemr_ok = bool(existing_jhemr)

    def plan_target_action(target_system: str, fingerprint: str) -> IdentitySyncAction:
        action = IdentitySyncAction(
            batch_id=batch_id,
            action_seq=1 if target_system == "CDMS" else 2,
            target_system=target_system,
            action_type="account_sync",
            target_table="identity_target",
            emp_no_masked=emp_no,
            account_fingerprint=fingerprint,
            params_summary={
                "run_id": run_id,
                "subtask": "main_account_sync",
                **{
                    key: value
                    for key, value in {
                        **_person_trace(db, emp_no),
                        "job_title": candidate.get("job_title") or "",
                    }.items()
                    if value
                },
            },
            subtask_code="main_account_sync",
            status="planned",
        )
        db.add(action)
        db.flush()
        return action

    def close_target_action(action: IdentitySyncAction, *, status: str, result: dict[str, Any] | None = None, reason: str | None = None) -> None:
        action.status = status
        action.rows_affected = 1 if status == "executed" else 0
        action.reason_code = reason
        if result and status == "failed":
            action.error_class = "target_write"
            action.error_code_masked = error_code_masked(result.get("error"))
        action.error_message = None
        action.executed_at = _now()

    # CDMS target (independent, with limited retry)
    cdms_action = plan_target_action("CDMS", fp_cdms)
    if not cdms_ok:
        for attempt in range(max_retries + 1):
            cdms_result = _apply_cdms_target(db, batch_id, emp_no, classification, dept_codes, fp_cdms, reconcile_existing=reconcile_existing, job_title=candidate.get("job_title"))
            cdms_ok = cdms_result.get("status") == "success"
            if cdms_ok or cdms_result.get("note") == "idempotent_skip":
                cdms_ok = True
                break
            if attempt < max_retries:
                logger.warning("CDMS attempt %d failed for fingerprint=%s, retrying", attempt + 1, short_fingerprint(fp_cdms))
        # 2026-08-20：门禁阻断时 _apply_*_target 返回 success+pending_reconcile
        # （软阻断设计，供下次夜间重试），但动作记录必须如实——记
        # skipped/blocked_gates，不得记成 executed/success。
        cdms_blocked = cdms_ok and cdms_result.get("note") == "pending_reconcile"
        batch.cdms_status = "skipped" if cdms_blocked else ("success" if cdms_ok else cdms_result.get("status", "failed"))
        close_target_action(cdms_action, status="skipped" if cdms_blocked else ("executed" if cdms_ok else "failed"),
                            result=None if cdms_blocked else cdms_result,
                            reason="blocked_gates" if cdms_blocked else None)
    else:
        batch.cdms_status = "skipped"
        close_target_action(cdms_action, status="skipped", reason="already_managed")

    # JHEMR target (independent, with limited retry)
    jhemr_action = plan_target_action("JHEMR", fp_jhemr)
    if not jhemr_ok:
        for attempt in range(max_retries + 1):
            jhemr_result = _apply_jhemr_target(db, batch_id, emp_no, classification, dept_codes, fp_jhemr, reconcile_existing=reconcile_existing, job_title=candidate.get("job_title"))
            jhemr_ok = jhemr_result.get("status") == "success"
            if jhemr_ok or jhemr_result.get("note") == "idempotent_skip":
                jhemr_ok = True
                break
            if attempt < max_retries:
                logger.warning("JHEMR attempt %d failed for fingerprint=%s, retrying", attempt + 1, short_fingerprint(fp_jhemr))
        jhemr_blocked = jhemr_ok and jhemr_result.get("note") == "pending_reconcile"
        batch.jhemr_status = "skipped" if jhemr_blocked else ("success" if jhemr_ok else jhemr_result.get("status", "failed"))
        close_target_action(jhemr_action, status="skipped" if jhemr_blocked else ("executed" if jhemr_ok else "failed"),
                            result=None if jhemr_blocked else jhemr_result,
                            reason="blocked_gates" if jhemr_blocked else None)
    else:
        batch.jhemr_status = "skipped"
        close_target_action(jhemr_action, status="skipped", reason="already_managed")

    # READBACK: verify applied state matches plan (plan 107 pipeline step 5)
    readback_ok = True
    if cdms_ok and batch.cdms_status == "success":
        rb = _readback_cdms_target(db, batch_id, emp_no, fp_cdms)
        if not rb.get("consistent", True):
            readback_ok = False
            batch.cdms_status = "readback_mismatch"
    if jhemr_ok and batch.jhemr_status == "success":
        rb = _readback_jhemr_target(db, batch_id, emp_no, fp_jhemr)
        if not rb.get("consistent", True):
            readback_ok = False
            batch.jhemr_status = "readback_mismatch"

    # Final status
    if cdms_ok and jhemr_ok and readback_ok:
        batch.status = "success"
    elif cdms_ok or jhemr_ok:
        batch.status = "partial_target_success"
    else:
        batch.status = "failed"

    batch.finished_at = _now()
    db.flush()

    return {"status": "success" if (cdms_ok and jhemr_ok and readback_ok) else ("partial" if (cdms_ok or jhemr_ok) else "failed")}

def _check_hmac_key_nonempty() -> bool:
    """HMAC key must actually be loadable (not just the file existing)."""
    try:
        from ...services.identity_hmac import _load_hmac_key  # type: ignore
        return bool(_load_hmac_key(settings.identity_hmac_key_ref))
    except Exception:
        return False

def check_write_gates(db: Session) -> dict[str, Any]:
    """All gates must pass before any business-DB write.

    Fail-closed by construction: the flags default to False/empty, so the
    bridge is never reached unless the operator explicitly confirms each gate.
    """
    from pathlib import Path
    from ...services.credentials import resolve

    def _ref_present(ref: str | None) -> bool:
        if not ref:
            return False
        if ref.startswith("file://"):
            return Path(ref[7:]).is_file()
        if ref.startswith("env:"):
            return bool(resolve(ref)[0])
        return False

    gates: list[dict[str, Any]] = []

    gates.append({
        "gate": "identity_sync_enabled",
        "passed": bool(settings.identity_sync_enabled),
        "detail": "APP_IDENTITY_SYNC_ENABLED must be true for any write",
    })
    gates.append({
        "gate": "hmac_key_present",
        "passed": _ref_present(settings.identity_hmac_key_ref),
        "detail": "identity_hmac.key credential must exist",
    })
    gates.append({
        "gate": "cdms_write_credential_present",
        "passed": _ref_present(settings.identity_sync_cdms_credential_ref),
        "detail": "CDMS write credential file must exist",
    })
    gates.append({
        "gate": "jhemr_write_credential_present",
        "passed": _ref_present(settings.identity_sync_jhemr_credential_ref),
        "detail": "JHEMR write credential file must exist",
    })
    gates.append({
        "gate": "password_write_enabled",
        "passed": bool(settings.identity_jhemr_password_write_enabled),
        "detail": "JHEMR default password write gate (SM4 cross-validated) must be enabled",
    })
    gates.append({
        "gate": "cdms_fid_semantics_confirmed",
        "passed": bool(settings.identity_cdms_fid_semantics_confirmed),
        "detail": "CDMS FID/FUSER/FUPDATEUSER semantics must be confirmed from live DB/vendor evidence",
    })
    gates.append({
        "gate": "cdms_ftype_write_forbidden",
        "passed": bool(settings.identity_cdms_ftype_write_forbidden),
        "detail": "CDMS FTYPE 8/32 writes are permanently forbidden",
    })
    gates.append({
        "gate": "no_delete_actions",
        "passed": True,
        "detail": "identity sync never issues DELETE",
    })
    gates.append({
        "gate": "phase_d_approval_version",
        "passed": bool(settings.identity_phase_d_approval_version),
        "detail": "DBA least-privilege/Phase D approval must be recorded before apply",
    })

    passed = all(g["passed"] for g in gates)
    return {"all_passed": passed, "gates": gates}

def run_validation_batch(db: Session) -> dict[str, Any]:
    # 调用时从门面命名空间解析 patch 靶点（测试对门面的字符串 patch 生效）
    from ..identity_sync_orchestrator import _apply_cdms_target, _apply_jhemr_target
    """Execute the fixed doctor_nurse_dual_target_v1 validation batch.

    Selects one doctor and one nurse who do NOT exist in either CDMS or JHEMR.
    Fixed max 2 persons, 4 target actions. No third person allowed.
    """
    candidates = select_nightly_candidates(db)

    # Find one doctor and one nurse not in either target
    doctor = None
    nurse = None
    for c in candidates:
        if c["classification"] == "doctor" and doctor is None:
            doctor = c
        elif c["classification"] == "nurse" and nurse is None:
            nurse = c
        if doctor and nurse:
            break

    if not doctor or not nurse:
        return {"status": "blocked_no_candidate", "reason": "No eligible doctor or nurse found absent from both targets"}

    run_id = f"VAL-{uuid.uuid4().hex[:12]}"
    batch_id = f"VALB-{uuid.uuid4().hex[:8]}"

    run_record = IdentitySchedulerRun(
        run_id=run_id,
        triggered_by="validation",
        status="running",
        started_at=_now(),
    )
    db.add(run_record)

    # Create validation batch
    batch = IdentitySyncBatch(
        batch_id=batch_id,
        batch_type="validation",
        validation_mode="doctor_nurse_dual_target_v1",
        scheduler_run_id=run_id,
        status="applying",
        template_version=TEMPLATE_VERSION,
        idempotency_key=f"validation:{run_id}",
        started_at=_now(),
    )
    db.add(batch)
    db.flush()

    # Execute 4 target actions in order: doctor-CDMS, doctor-JHEMR, nurse-CDMS, nurse-JHEMR
    results = []
    execution_order = [
        ("doctor", "CDMS", doctor),
        ("doctor", "JHEMR", doctor),
        ("nurse", "CDMS", nurse),
        ("nurse", "JHEMR", nurse),
    ]

    paused = False
    for role, target, person in execution_order:
        if paused:
            results.append({"role": role, "target": target, "status": "paused"})
            continue

        fp = compute_account_fingerprint(person["emp_no"], target, settings.identity_hmac_key_ref)
        if target == "CDMS":
            result = _apply_cdms_target(db, batch_id, person["emp_no"], person["classification"], person["dept_codes"], fp)
        else:
            result = _apply_jhemr_target(db, batch_id, person["emp_no"], person["classification"], person["dept_codes"], fp)

        results.append({"role": role, "target": target, "status": result.get("status"), "account_fingerprint": short_fingerprint(fp)})

        if result.get("status") == "failed":
            paused = True

    # Determine overall status
    statuses = [r["status"] for r in results]
    if all(s == "success" for s in statuses):
        batch.status = "success"
        run_record.status = "success"
    elif any(s == "success" for s in statuses):
        batch.status = "partial_target_success"
        run_record.status = "failed"
    else:
        batch.status = "failed"
        run_record.status = "failed"

    batch.finished_at = _now()
    run_record.finished_at = _now()
    run_record.report_summary = {"validation_mode": "doctor_nurse_dual_target_v1", "results": results}
    db.commit()

    return {
        "status": batch.status,
        "run_id": run_id,
        "batch_id": batch_id,
        "validation_mode": "doctor_nurse_dual_target_v1",
        "results": results,
        "max_persons": 2,
        "max_actions": 4,
    }

def run_gate_checks(db: Session) -> dict[str, Any]:
    """Run all pre-execution gate checks for nightly enablement."""
    gates: list[dict[str, Any]] = []

    gates.append({"gate": "identity_sync_enabled", "passed": bool(settings.identity_sync_enabled), "detail": "APP_IDENTITY_SYNC_ENABLED"})
    gates.append({"gate": "nightly_disabled_by_default", "passed": not settings.identity_nightly_enabled, "detail": "APP_IDENTITY_NIGHTLY_ENABLED must be false until Phase D passes"})

    cdms_mappings = db.scalars(select(IdentityRoleMapping).where(IdentityRoleMapping.target_system == "CDMS", IdentityRoleMapping.is_active.is_(True))).all()
    jhemr_mappings = db.scalars(select(IdentityRoleMapping).where(IdentityRoleMapping.target_system == "JHEMR", IdentityRoleMapping.is_active.is_(True))).all()
    gates.append({"gate": "role_mappings_configured", "passed": len(cdms_mappings) >= 3 and len(jhemr_mappings) >= 3, "detail": f"CDMS={len(cdms_mappings)}, JHEMR={len(jhemr_mappings)}"})

    active_batch = db.scalar(select(IdentitySyncBatch).where(IdentitySyncBatch.status.in_(["applying", "confirmed"])))
    gates.append({"gate": "no_active_batch", "passed": active_batch is None, "detail": "No batch in applying state"})

    cb_cdms = check_circuit_breaker(db, "nightly_cdms")
    cb_jhemr = check_circuit_breaker(db, "nightly_jhemr")
    gates.append({"gate": "circuit_breakers_closed", "passed": not cb_cdms["open"] and not cb_jhemr["open"], "detail": f"CDMS={cb_cdms['consecutive_failures']}, JHEMR={cb_jhemr['consecutive_failures']}"})

    # 112 B1/B2：写入门禁（fail-closed）。任一不满足则整批不写。
    write_gates = check_write_gates(db)
    gates.append({
        "gate": "write_gates",
        "passed": write_gates["all_passed"],
        "detail": "; ".join(f"{g['gate']}={'pass' if g['passed'] else 'FAIL'}" for g in write_gates["gates"]),
    })

    all_passed = all(g["passed"] for g in gates)
    return {"all_passed": all_passed, "gates": gates}

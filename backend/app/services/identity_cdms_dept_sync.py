"""Daily CDMS multi-department reconciliation subtask.

Additive-only counterpart of :mod:`identity_dept_sync` for the CDMS target:

* missing ``CDMS.T_MSS_AUTHMAPPING`` ``FTYPE='2'`` department rows are
  inserted (``'8'``/``'32'`` interface/log types are never written);
* missing ``CDMS.T_MSS_HOSPITALFOFFN`` rows are inserted per exact
  ``(LOGINNAME, FOFFIN)`` pair, so one person can hold several departments;
* departments missing from ``CDMS.TOFFIM`` are skipped and reported — never
  synthesised (prevents writing orphan departments such as 040468/040469);
* no ``DELETE``: existing rows are never removed.

The expected side reuses ``identity_dept_sync._read_expected_platform`` so the
managed population (doctors + nurses + pharmacists) stays single-sourced.
Audit actions follow ``identity_dept_sync`` (HMAC value fingerprints plus
``create_action`` trace); ``report_summary`` contains aggregate counters and
non-PII missing ``TOFFIM`` department codes only.
"""

from __future__ import annotations

from typing import Any

from ..core.config import settings
from .cdms_identity_adapter import CdmsIdentityAdapter
from .identity_dept_sync import _read_expected_platform
from .identity_hmac import compute_account_fingerprint
from .identity_sync_audit import AuditWriteError, create_action, finish_action
from .identity_sync_status import error_code_masked, increment_error, short_fingerprint

SUBTASK_CODE = "cdms_user_dept_sync"
TARGET_MAX_ROWS = 20_000

_AUTH_TABLE = "CDMS.T_MSS_AUTHMAPPING"
_FOFFN_TABLE = "CDMS.T_MSS_HOSPITALFOFFN"


class CdmsDeptSyncError(RuntimeError):
    """A fail-closed CDMS dept subtask error."""


def _text(value: Any) -> str | None:
    value = None if value is None else str(value).strip()
    return value or None


def _adapter() -> CdmsIdentityAdapter:
    return CdmsIdentityAdapter(
        credential_ref=settings.identity_sync_cdms_credential_ref,
        cdms_host=settings.identity_sync_cdms_host,
        cdms_port=settings.identity_sync_cdms_port,
        cdms_service=settings.identity_sync_cdms_service,
        jump_host=settings.his_source_jump_host,
        jump_port=settings.his_source_jump_port,
        jump_user=settings.his_source_jump_user,
        jump_key=settings.his_source_jump_key or None,
        oracle_client_lib=settings.his_source_oracle_client_lib or "/opt/oracle",
    )


def build_cdms_dept_plan(
    expected: dict[str, dict[str, Any]],
    target_users: set[str],
    target_auth_depts: dict[str, set[str]],
    target_foffn_depts: dict[str, set[str]],
    target_toffim: dict[str, str],
) -> dict[str, Any]:
    """Pure comparison → additive AUTHMAPPING/HOSPITALFOFFN rows.

    A department absent from ``TARGET_TOFFIM`` is skipped for writing and
    reported in ``missing_target_dict_depts`` (never synthesised).
    """
    auth_dept_adds: list[tuple[str, str]] = []
    foffn_adds: list[tuple[str, str, str]] = []
    missing_dict_depts: set[str] = set()
    skipped_equal = 0
    skipped_no_user = 0
    skipped_missing_dict = 0

    for emp in sorted(expected):
        info = expected[emp]
        if emp not in target_users:
            skipped_no_user += 1
            continue
        emp_auth = target_auth_depts.get(emp, set())
        emp_foffn = target_foffn_depts.get(emp, set())
        valid_depts: list[str] = []
        missing_for_emp = False
        for raw_dept in info.get("depts") or []:
            dept = _text(raw_dept)
            if not dept:
                continue
            if dept not in target_toffim:
                missing_dict_depts.add(dept)
                skipped_missing_dict += 1
                missing_for_emp = True
                continue
            valid_depts.append(dept)
            if dept not in emp_auth:
                auth_dept_adds.append((emp, dept))
            if dept not in emp_foffn:
                foffn_adds.append((emp, dept, target_toffim[dept]))
        if (
            valid_depts
            and not missing_for_emp
            and all(d in emp_auth and d in emp_foffn for d in valid_depts)
        ):
            skipped_equal += 1

    missing_sorted = sorted(missing_dict_depts)
    return {
        "auth_dept_adds": auth_dept_adds,
        "foffn_adds": foffn_adds,
        "skipped_equal": skipped_equal,
        "skipped_no_user": skipped_no_user,
        "skipped_missing_dict": skipped_missing_dict,
        "missing_target_dict_depts": missing_sorted,
        "missing_target_dict_dept_count": len(missing_sorted),
    }


def _cdms_dept_value_fingerprint(emp_no: str, kind: str, value: str) -> str:
    return compute_account_fingerprint(
        f"{emp_no}\x1f{kind}\x1f{value}", "CDMS_DEPT_VALUE", settings.identity_hmac_key_ref,
    )


def reconcile_pending_cdms_dept_actions(
    db,
    expected: dict[str, dict[str, Any]],
    target_auth_depts: dict[str, set[str]],
    target_foffn_depts: dict[str, set[str]],
) -> dict[str, int]:
    """Close prior planned CDMS dept actions only when target state is provable."""
    from sqlalchemy import select
    from ..models.identity_sync import IdentitySyncAction

    rows = list(db.scalars(
        select(IdentitySyncAction).where(
            IdentitySyncAction.subtask_code == SUBTASK_CODE,
            IdentitySyncAction.action_type.in_(["cdms_auth_dept_add", "cdms_foffn_dept_add"]),
            IdentitySyncAction.status == "planned",
        ).limit(TARGET_MAX_ROWS)
    ).all())
    if len(rows) >= TARGET_MAX_ROWS:
        raise CdmsDeptSyncError("pending_audit_row_limit_exceeded")
    if not rows:
        return {"reconciled": 0, "unresolved": 0}
    by_account: dict[str, str] = {
        compute_account_fingerprint(emp, "CDMS", settings.identity_hmac_key_ref): emp
        for emp in expected
    }
    reconciled = 0
    unresolved = 0
    for row in rows:
        emp = by_account.get(str(row.account_fingerprint or ""))
        params = row.params_summary or {}
        action_type = str(row.action_type or "")
        if not emp:
            unresolved += 1
            continue
        if action_type == "cdms_auth_dept_add":
            proven = any(
                d in target_auth_depts.get(emp, set())
                and params.get("value_fingerprint") == _cdms_dept_value_fingerprint(emp, "auth_dept", d)
                for d in expected[emp].get("depts") or []
            )
        elif action_type == "cdms_foffn_dept_add":
            proven = any(
                d in target_foffn_depts.get(emp, set())
                and params.get("value_fingerprint") == _cdms_dept_value_fingerprint(emp, "foffn_dept", d)
                for d in expected[emp].get("depts") or []
            )
        else:
            proven = False
        if proven:
            finish_action(
                db, row, status="executed", rows_affected=1,
                reason_code="reconciled_after_completion_audit_failure",
            )
            reconciled += 1
        else:
            unresolved += 1
    return {"reconciled": reconciled, "unresolved": unresolved}


def sync_cdms_user_depts_daily(
    *, run_id: str | None, db=None, plan_only: bool = False,
) -> dict[str, Any]:
    """Run the daily CDMS user-dept subtask with HMAC-only reporting."""
    result: dict[str, Any] = {
        "status": "running", "run_id": run_id, "planned_count": 0,
        "auth_dept_rows_added": 0, "foffn_rows_added": 0,
        "skipped_equal": 0, "skipped_no_user": 0, "skipped_missing_dict": 0,
        "missing_target_dict_depts": [], "missing_target_dict_dept_count": 0,
        "failed": 0, "error_classes": {}, "failed_fingerprints": [],
    }
    if db is None or not run_id:
        increment_error(result["error_classes"], "audit_config", "MissingAuditContext")
        result["status"] = "misconfigured"
        return result

    # Fail-closed: run mode first, then the global write switches.  Any of
    # these returning a skip means zero target connection / zero target write.
    from .identity_sync_action_gate import gate_legacy_identity_write

    mode_gate = gate_legacy_identity_write(db, "cdms_dept_sync")
    if not mode_gate.allowed:
        result["status"] = "skipped"
        result["reason"] = mode_gate.reason
        return result
    if not settings.identity_sync_enabled:
        result["status"] = "skipped"
        result["reason"] = "identity_sync_disabled"
        return result
    if not settings.identity_cdms_dept_sync_enabled:
        result["status"] = "skipped"
        result["reason"] = "cdms_dept_sync_disabled"
        return result
    if not settings.identity_cdms_fid_semantics_confirmed:
        result["status"] = "skipped"
        result["reason"] = "cdms_fid_semantics_not_confirmed"
        return result

    try:
        expected = _read_expected_platform(db)
        result["source"] = {"managed_persons": len(expected)}
        if not expected:
            result["status"] = "success"
            result["reason"] = "no_managed_persons"
            return result
    except Exception as exc:
        increment_error(result["error_classes"], "source_select", exc)
        result["status"] = "failed"
        return result

    adapter: CdmsIdentityAdapter | None = None
    try:
        adapter = _adapter()
        adapter.connect()
        try:
            snapshot = adapter.fetch_dept_sync_snapshot(max_rows=TARGET_MAX_ROWS)
        except RuntimeError as exc:
            if str(exc) == "target_row_limit_exceeded":
                raise CdmsDeptSyncError("target_row_limit_exceeded") from exc
            raise
        result["target"] = snapshot.get("counts") or {}
        target_users = snapshot.get("target_users") or set()
        target_toffim = snapshot.get("target_toffim") or {}
        if not target_toffim:
            raise CdmsDeptSyncError("target_dept_dict_empty")
        if not target_users:
            raise CdmsDeptSyncError("target_users_empty")
        reconciliation = reconcile_pending_cdms_dept_actions(
            db,
            expected,
            snapshot.get("target_auth_depts") or {},
            snapshot.get("target_foffn_depts") or {},
        )
        result["reconciled_pending_audit"] = reconciliation["reconciled"]
        if reconciliation["unresolved"]:
            raise CdmsDeptSyncError("pending_audit_unresolved")
        plan = build_cdms_dept_plan(
            expected,
            target_users,
            snapshot["target_auth_depts"],
            snapshot["target_foffn_depts"],
            target_toffim,
        )
        auth_dept_adds = plan["auth_dept_adds"]
        foffn_adds = plan["foffn_adds"]
        result["planned_count"] = len(auth_dept_adds) + len(foffn_adds)
        result["skipped_equal"] = plan["skipped_equal"]
        result["skipped_no_user"] = plan["skipped_no_user"]
        result["skipped_missing_dict"] = plan["skipped_missing_dict"]
        result["missing_target_dict_depts"] = plan["missing_target_dict_depts"]
        result["missing_target_dict_dept_count"] = plan["missing_target_dict_dept_count"]
        result["plan"] = {
            "auth_dept_adds": len(auth_dept_adds),
            "foffn_adds": len(foffn_adds),
        }
        if plan_only or (not auth_dept_adds and not foffn_adds):
            result["status"] = "success"
            if not auth_dept_adds and not foffn_adds:
                result["reason"] = "no_changes"
            else:
                result["reason"] = "plan_only"
            return result

        actions: list[tuple[str, str, Any]] = []
        try:
            for emp, dept in auth_dept_adds:
                fingerprint = compute_account_fingerprint(
                    emp, "CDMS", settings.identity_hmac_key_ref,
                )
                action = create_action(
                    db, run_id=run_id, fingerprint=fingerprint,
                    target_system="CDMS", subtask_code=SUBTASK_CODE,
                    action_type="cdms_auth_dept_add",
                    target_table=_AUTH_TABLE,
                    value_fingerprint=_cdms_dept_value_fingerprint(emp, "auth_dept", dept),
                    emp_no=emp,
                )
                if action is None:
                    raise AuditWriteError("action_audit_missing")
                actions.append((emp, fingerprint, action))
            for emp, dept, _dept_type in foffn_adds:
                fingerprint = compute_account_fingerprint(
                    emp, "CDMS", settings.identity_hmac_key_ref,
                )
                action = create_action(
                    db, run_id=run_id, fingerprint=fingerprint,
                    target_system="CDMS", subtask_code=SUBTASK_CODE,
                    action_type="cdms_foffn_dept_add",
                    target_table=_FOFFN_TABLE,
                    value_fingerprint=_cdms_dept_value_fingerprint(emp, "foffn_dept", dept),
                    emp_no=emp,
                )
                if action is None:
                    raise AuditWriteError("action_audit_missing")
                actions.append((emp, fingerprint, action))
        except AuditWriteError:
            for _emp, _fingerprint, action in actions:
                try:
                    finish_action(
                        db, action, status="failed",
                        error_class="audit_write",
                        reason_code="planned_batch_aborted_before_target_write",
                    )
                except AuditWriteError:
                    break
            raise

        try:
            batch_result = adapter.apply_user_dept_changes(
                auth_dept_adds=auth_dept_adds,
                foffn_adds=foffn_adds,
            )
        except Exception as exc:
            result["failed"] = len(actions)
            increment_error(result["error_classes"], "target_write", exc)
            for _emp, fingerprint, action in actions:
                if len(result["failed_fingerprints"]) < 3:
                    result["failed_fingerprints"].append(short_fingerprint(fingerprint))
                try:
                    finish_action(
                        db, action, status="failed",
                        error_class="target_write",
                        error_code=error_code_masked(exc),
                    )
                except AuditWriteError:
                    increment_error(result["error_classes"], "audit_write", "AuditWriteError")
                    raise
            result["status"] = "failed"
            return result

        result["auth_dept_rows_added"] = int(batch_result.get("auth_dept_rows_added") or 0)
        result["foffn_rows_added"] = int(batch_result.get("foffn_rows_added") or 0)
        completion_done = 0
        try:
            for _emp, _fingerprint, action in actions:
                finish_action(db, action, status="executed", rows_affected=1)
                completion_done += 1
        except AuditWriteError:
            result["target_committed_pending_audit"] = len(actions) - completion_done
            increment_error(result["error_classes"], "target_committed_pending_audit", "AuditWriteError")
            raise
        result["status"] = "success"
    except AuditWriteError:
        increment_error(result["error_classes"], "audit_write", "AuditWriteError")
        result["status"] = "failed"
    except Exception as exc:
        increment_error(result["error_classes"], "target_select_or_metadata", exc)
        result["status"] = "misconfigured" if isinstance(exc, CdmsDeptSyncError) else "failed"
    finally:
        if adapter is not None:
            try:
                adapter.close()
            except Exception:
                increment_error(result["error_classes"], "target_close", "AdapterCloseError")
    return result

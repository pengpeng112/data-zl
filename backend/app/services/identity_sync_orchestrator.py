"""Identity sync orchestrator: full auto pipeline per plan 107.

Pipeline: collect -> preflight -> plan -> apply -> readback -> reconcile -> report.
Two independent targets (CDMS, JHEMR) with independent transactions.
No human approval for normal nightly batches. No confirmation token.
HMAC account fingerprint binding. Circuit breaker. Idempotent.

215 Day5 拆分说明：
  实现移至 identity_sync_parts/*（foundation/candidates/account_state/classify/
  candidate_actions）。本文件保留：①全部字符串 patch 靶点函数
  （_fetch_jhemr_existing_emp_nos/_apply_cdms_target/_apply_jhemr_target/
  _readback_cdms_target/_readback_jhemr_target）——测试
  ``patch("app.services.identity_sync_orchestrator.X")`` 必须命中本模块命名空间；
  ②关键编排 run_nightly_pipeline；③旧命名空间全量兼容重导出（同一对象身份）。
  parts 内对 patch 靶点的调用经函数内延迟导入本模块，patch 对新调用链生效。
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from ..core.config import settings  # noqa: F401  # patch 靶点（共享对象）
from ..models.identity import IdentityPerson, IdentityPersonDepartment, IdentityPersonSource  # noqa: F401
from ..models.identity_sync import (  # noqa: F401
    IdentitySyncBatch,
    IdentitySyncAction,
    IdentitySyncWatermark,
    IdentityRoleMapping,
    IdentityProtectedAccount,
    IdentityManagedRelation,
    IdentitySyncCompensation,
    IdentityClassificationRecord,
    IdentityDistributedLock,
    IdentitySchedulerRun,
    IdentityCircuitBreaker,
    IdentityAccountStateDecision,
    IdentityAccountStateAttempt,
)
from ..services.identity_classification import allowed_additional_group_classes  # noqa: F401
from ..services.identity_hmac import (  # noqa: F401
    compute_account_fingerprint,
    compute_action_hash,
    compute_idempotency_key,
    compute_batch_fingerprint,
)
from ..services.identity_watermark import advance_watermark, get_watermark, max_watermark, window_start  # noqa: F401
from ..services.identity_sync_audit import _person_trace  # noqa: F401
from ..services.identity_sync_status import error_code_masked, short_fingerprint  # noqa: F401
from ..services.identity_time import (  # noqa: F401
    as_aware as _as_aware,
    is_after_modified_watermark as _is_after_modified_watermark,
)
from ..services.identity_sync_action_gate import (  # noqa: F401
    current_run_mode,
    approved_disable_persons,
    dispatch_identity_state_action,
    get_or_open_window,
    mark_reservation,
    person_is_protected,
    protection_mapping_report,
    reserve_window_slot,
    window_reservation_status,
    IdentityWindowBudget,
)

logger = logging.getLogger(__name__)

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"

# ── parts 兼容重导出（同一对象身份；消费者与测试零改动）──────────────────
from .identity_sync_parts.account_state import (  # noqa: F401,E402
    _latest_executed_disable_at,
    _origin_disable_evidence,
    _process_account_state_person,
    _record_state_attempt,
)
from .identity_sync_parts.candidate_actions import (  # noqa: F401,E402
    _check_hmac_key_nonempty,
    _process_deactivate_candidate,
    _process_single_candidate,
    check_write_gates,
    run_gate_checks,
    run_validation_batch,
)
from .identity_sync_parts.candidates import (  # noqa: F401,E402
    _account_state_actions_enabled,
    _latest_attempt,
    _latest_decisions_by_person,
    _active_candidate_activity_times,
    _missing_retry_targets,
    _modified_employee_times,
    _person_is_protected,
    _protected_target_accounts,
    select_account_state_actions,
    select_deactivate_candidates,
    select_nightly_candidates,
)
from .identity_sync_parts.classify import (  # noqa: F401,E402
    _compute_change_stats,
    _display_name,
    _get_person_depts,
    _get_role_mapping,
    _register_managed,
    check_thresholds,
)
from .identity_sync_parts.foundation import (  # noqa: F401,E402
    _action_hash,
    _mask_emp_no,
    _now,
    _now_shanghai,
    _strip_sensitive,
    acquire_lock,
    check_circuit_breaker,
    record_failure,
    record_success,
    release_lock,
)

def _fetch_jhemr_existing_emp_nos(candidates: list[dict]) -> set[str] | None:
    """W10 方案 C：查候选中 JHEMR 已存在账号（现存用户首次纳管对齐）。

    返回 None 表示存在性检查失败——调用方按全部「真实新建号」处理（保守，
    熔断按旧语义触发），绝不因检查失败而放宽门禁。
    """
    if not candidates:
        return set()
    try:
        from .jhemr_identity_adapter import JhemrIdentityAdapter

        adapter = JhemrIdentityAdapter(
            credential_ref=settings.identity_sync_jhemr_credential_ref,
            hospital_no=settings.identity_sync_jhemr_hospital_no,
            jump_host=settings.his_source_jump_host,
            jump_port=settings.his_source_jump_port,
            jump_user=settings.his_source_jump_user,
            jump_key=settings.his_source_jump_key or None,
            db_host=settings.identity_sync_jhemr_host,
            db_port=settings.identity_sync_jhemr_port,
            db_name=settings.identity_sync_jhemr_dbname,
        )
        existing: set[str] = set()
        with adapter:
            for c in candidates:
                if adapter.user_exists(c["emp_no"]):
                    existing.add(c["emp_no"])
        return existing
    except Exception:
        return None

def run_nightly_pipeline(db: Session, *, triggered_by: str = "nightly_cron", refresh_source: bool = False) -> dict[str, Any]:
    """Execute the full nightly pipeline. Auto-advances without human approval.

    Pipeline: collect -> preflight -> plan -> apply -> readback -> reconcile -> report.
    Two independent targets per candidate. Each target is an independent transaction.
    """
    run_id = f"RUN-{uuid.uuid4().hex[:12]}"
    lock_key = "identity_nightly_sync"
    holder = f"nightly_{run_id}"

    declared_provider = str(getattr(settings, "identity_scheduler_provider", "disabled") or "disabled")
    providers = ({declared_provider} if declared_provider != "disabled" else set())
    if settings.identity_nightly_enabled:
        providers.add("apscheduler")
    if len(providers) > 1:
        run_record = IdentitySchedulerRun(
            run_id=run_id,
            triggered_by=triggered_by,
            status="misconfigured",
            started_at=_now(),
            finished_at=_now(),
            provider_code="multiple",
            report_summary={"reason": "multiple_scheduler_providers", "providers": sorted(providers)},
        )
        db.add(run_record)
        db.commit()
        try:
            from .identity_sync_audit import record_alert
            record_alert(db, run_id=run_id, alert_type="dual_scheduler", severity="error", error_class="multiple_providers", detail={"providers": sorted(providers)})
        except Exception:
            pass
        return {"status": "misconfigured", "reason": "multiple_scheduler_providers", "run_id": run_id}

    # Acquire distributed lock
    if not acquire_lock(db, lock_key, holder, settings.identity_nightly_max_runtime_seconds):
        return {"status": "skipped", "reason": "lock_held", "run_id": run_id}

    run_record = IdentitySchedulerRun(
        run_id=run_id,
        triggered_by=triggered_by,
        status="running",
        lock_holder=holder,
        started_at=_now(),
        circuit_breaker_triggered=False,
        provider_code=declared_provider if declared_provider != "disabled" else ("apscheduler" if settings.identity_nightly_enabled else "unknown"),
        provider_heartbeat_at=_now(),
    )
    db.add(run_record)
    db.flush()

    try:
        # Check circuit breakers
        for target in ("cdms", "jhemr"):
            cb_state = check_circuit_breaker(db, f"nightly_{target}")
            if cb_state["open"]:
                run_record.status = "failed"
                run_record.circuit_breaker_triggered = True
                run_record.circuit_breaker_dimension = f"nightly_{target}"
                run_record.finished_at = _now()
                db.commit()
                try:
                    from .identity_sync_audit import record_alert
                    record_alert(db, run_id=run_id, alert_type="circuit_breaker_open", severity="error", error_class=f"nightly_{target}", detail={"target": target})
                except Exception:
                    pass
                return {"status": "failed", "reason": "circuit_breaker_open", "target": target, "run_id": run_id}

        # COLLECT: refresh the platform identity master from read-only HIS,
        # then classify and select the configured MODIFIEDTIME increment.
        run_mode = current_run_mode()
        collection_stats: dict[str, Any] = {"status": "not_refreshed"}
        if refresh_source:
            from .his_identity_sync import sync_his_identity
            collection_stats = sync_his_identity(
                db, operator="identity-nightly", dry_run=False, write_audit=True,
            )
        # P0-5：enforce 时动作必须以本轮成功完整采集为依据；重放场景须由
        # 调用方明确提供并核验 collection_run_id（此处至少要求本轮刷新）。
        collection_started_at = None
        source_complete = True
        if isinstance(collection_stats, dict):
            source_complete = bool(collection_stats.get("source_complete", refresh_source is False))
            started_raw = collection_stats.get("collection_started_at")
            if started_raw:
                try:
                    collection_started_at = _as_aware(datetime.fromisoformat(str(started_raw)))
                except ValueError:
                    collection_started_at = None
        if settings.identity_dual_source_enforce and refresh_source and not source_complete:
            collection_started_at = datetime(1970, 1, 1, tzinfo=timezone.utc)  # 使旧决策全部失效
        # The preflight fills IdentityPerson.classification / conflict_flag from
        # the collected HIS person sources — without it the candidate set would
        # always be empty (plan 107 §15.5 isolation rules are applied here).
        from .identity_classification_preflight import run_classification_preflight
        preflight_stats = run_classification_preflight(db)

        candidate_filter_stats: dict[str, int] = {}
        candidates = select_nightly_candidates(db, filter_stats=candidate_filter_stats)
        deactivate_candidates = select_deactivate_candidates(db)
        # 186 I2/I3：双来源分批状态对账。覆盖 employee-only 增量路径看不见的
        # SYS_USER-only 变化与存量积压；desired=disabled 的人员同时从 create
        # 候选中排除（select_nightly_candidates 已过滤）。
        account_state_actions = select_account_state_actions(
            db, run_id=run_id, captured_since=collection_started_at
        )
        as_window = account_state_actions.get("window") or {}
        if settings.identity_dual_source_enforce and account_state_actions["enforce"]:
            # 双来源路径接管员工停用场景（双目标），旧 employee-only JHEMR
            # 单目标路径跳过同一批人，避免对同一人重复写目标。
            # P0-20（2026-12-07 修正）：去重覆盖本窗执行集 + 全部 disabled
            # 判定人员。未进入本窗批准范围（积压待批）的人员同样必须从旧
            # 停用路径剔除——否则既绕过双来源审批走旧路径停用，又会推高
            # len(deactivate_candidates)+len(disables) 永久触发 max_deactivate
            # 熔断（同一批人在两条路径重复计数）。
            all_decided_disabled = {
                code for code, decision in _latest_decisions_by_person(db).items()
                if decision.desired_state == "disabled"
            }
            decided_disabled = (
                {entry["person_code"] for entry in account_state_actions["disables"]}
                | all_decided_disabled
            )
            deactivate_candidates = [
                c for c in deactivate_candidates if c["emp_no"] not in decided_disabled
            ]
        run_record.candidates_total = len(candidates)
        run_record.candidates_deactivate = len(deactivate_candidates) + len(account_state_actions["disables"])

        has_account_state_work = bool(
            account_state_actions["disables"] or account_state_actions["enables"]
        )
        # §13.5：早退口径只看采集完整性（截断/缺页/来源不完整）；unknown/
        # missing/积压是报告事实，不是夜跑异常——预算满的空窗是正常夜。
        has_unresolved = bool(
            account_state_actions.get("truncated")
            or account_state_actions.get("remaining")
            or account_state_actions.get("blocked_incomplete")
            or candidate_filter_stats.get("blocked_no_decision")
            or not source_complete
        )
        if not candidates and not deactivate_candidates and not has_account_state_work:
            # P0-5：仍有 blocked/truncated/remaining/来源不完整时不得记普通 success。
            run_record.status = "success" if not has_unresolved else "partial"
            run_record.success_count = 0
            run_record.failed_count = 0
            run_record.skipped_count = 0
            run_record.finished_at = _now()
            run_record.report_summary = {
                "note": "observe_zero_write" if run_mode == "observe" else (
                    "no_candidates" if not has_unresolved else "no_executable_candidates_with_unresolved"
                ),
                "run_mode": run_mode,
                "total": 0,
                "deactivate": 0,
                "preflight": preflight_stats,
                "collection": collection_stats,
                "candidate_filter": candidate_filter_stats,
                "account_state": account_state_actions,
            }
            db.commit()
            return {
                "status": run_record.status, "run_id": run_id, "candidates": 0, "deactivate": 0,
                "success_count": 0, "failed_count": 0, "skipped_count": 0,
                "preflight": preflight_stats, "run_mode": run_mode,
            }

        # 186 v1.10 §13.2：目标时钟只读采样（工程默认关闭，生产 observe 期开启；
        # 采样失败只降级 clock_health，不影响 disable-only 审计）。
        clock_health_report: dict[str, Any] = {"sampled": False, "reason": "sampling_disabled"}
        if getattr(settings, "identity_clock_sampling_enabled", False):
            try:
                from .identity_clock_health import evaluate_clock_health, _adapter_query_builder
                health = evaluate_clock_health(
                    jhemr_query=_adapter_query_builder("JHEMR"),
                    cdms_query=_adapter_query_builder("CDMS"),
                )
                clock_health_report = health.to_report()
            except Exception as exc:  # noqa: BLE001
                clock_health_report = {"sampled": False, "reason": f"{type(exc).__name__}"}

        # PREFLIGHT: threshold checks with real change composition
        # W10 方案 C：先做 JHEMR 存在性检查（失败→None→全部按真实新建保守处理）
        jhemr_existing = _fetch_jhemr_existing_emp_nos(candidates)
        stats = _compute_change_stats(db, candidates, jhemr_existing=jhemr_existing)
        # P0-20：阈值判定用本窗实际计划集（≤20），全体积压单列不隐去。
        stats["deactivate"] = len(deactivate_candidates) + len(account_state_actions["disables"])
        stats["account_state_backlog_pending"] = account_state_actions.get("backlog_pending", 0)
        stats["account_state_backlog_unapproved"] = account_state_actions.get("backlog_unapproved", 0)
        stats["account_state_enable"] = len(account_state_actions["enables"])
        stats["account_state_blocked_unknown"] = account_state_actions.get("blocked_unknown", 0)
        stats["account_state_blocked_protected"] = account_state_actions.get("blocked_protected", 0)
        stats["account_state_truncated"] = int(account_state_actions.get("truncated", False))
        stats["align_check"] = "ok" if jhemr_existing is not None else "failed_fallback_all_new"
        threshold_result = check_thresholds(candidates + deactivate_candidates, stats)
        if threshold_result.get("triggered"):
            run_record.status = "failed"
            run_record.circuit_breaker_triggered = True
            run_record.circuit_breaker_dimension = threshold_result["dimension"]
            run_record.report_summary = {
                "threshold": threshold_result,
                "stats": {k: v for k, v in stats.items() if k != "watermark_gap_hours"},
            }
            run_record.finished_at = _now()
            db.commit()
            try:
                from .identity_sync_audit import record_alert
                record_alert(db, run_id=run_id, alert_type="circuit_breaker_open", severity="error", error_class=threshold_result["dimension"], detail={"dimension": threshold_result["dimension"]})
            except Exception:
                pass
            return {"status": "failed", "reason": "threshold_exceeded", "dimension": threshold_result["dimension"], "run_id": run_id}

        # PLAN + APPLY。186 v1.10 P0-19：observe 全身份零写；disable_only
        # 仅执行双来源 disable（旧 create/align/legacy-lock 路径不执行）；
        # full 保留旧全量行为（仅隔离测试）。
        success_count = 0
        failed_count = 0
        skipped_count = 0
        deactivate_success = 0
        deactivate_failed = 0
        deactivate_skipped = 0

        legacy_apply_allowed = run_mode == "full"

        if legacy_apply_allowed:
            for candidate in deactivate_candidates:
                result = _process_deactivate_candidate(db, candidate, run_id)
                if result["status"] == "success":
                    deactivate_success += 1
                    success_count += 1
                elif result["status"] == "skipped":
                    deactivate_skipped += 1
                    skipped_count += 1
                else:
                    deactivate_failed += 1
                    failed_count += 1

            for candidate in candidates:
                result = _process_single_candidate(db, candidate, run_id, reconcile_existing=True)
                if result["status"] == "success":
                    success_count += 1
                elif result["status"] == "skipped":
                    skipped_count += 1
                else:
                    failed_count += 1
        else:
            # observe/disable_only：旧路径计划集保留在报告，零目标写入。
            skipped_count += len(deactivate_candidates) + len(candidates)

        # 186 I3：双目标账号启停（disable 先于 enable；每目标独立事务，
        # 部分成功记 partial，不并入 create/align 的成败口径）。
        as_success = 0
        as_failed = 0
        as_skipped = 0
        as_partial = 0
        as_blocked = 0
        # P1-7：状态分类分离（already_desired / target_missing / blocked 不互吞）。
        as_target_results: dict[str, dict[str, str]] = {}
        for entry in account_state_actions["disables"] + account_state_actions["enables"]:
            result = _process_account_state_person(db, entry, run_id)
            person_code = entry["person_code"]
            as_target_results[person_code] = result.get("targets") or {}
            if result["status"] == "success":
                as_success += 1
            elif result["status"] in {"skipped", "already_desired"}:
                as_skipped += 1
            elif result["status"] == "partial":
                as_partial += 1
            elif result["status"] in {"failed", "blocked"}:
                as_blocked += 1
            # 预算名额按最终结果持久标记（同对象重试不重复占额）。
            if as_window.get("window_key"):
                mark_reservation(
                    db, window_key=as_window["window_key"], person_code=person_code,
                    status="executed" if result["status"] == "success" else (
                        "failed" if result["status"] in {"failed", "partial"} else "reserved"
                    ),
                )
        # §13.5/P0-8：熔断与 failed_count 只反映真实目标写失败（failed/
        # pending_reconcile）；target_missing/partial 是可审计数据状态，
        # 不得推高熔断（否则缺失对象会让后续窗口全部被熔断饿死）。
        as_failed = sum(
            1 for targets in as_target_results.values()
            if any(v in {"failed", "pending_reconcile"} for v in targets.values())
        )
        success_count += as_success
        skipped_count += as_skipped
        failed_count += as_failed

        # RECONCILE + REPORT
        run_record.success_count = success_count
        run_record.failed_count = failed_count
        run_record.skipped_count = skipped_count
        run_record.candidates_new = stats["new"]

        if failed_count > 0 and success_count > 0:
            failure_rate = failed_count / (success_count + failed_count)
            if failure_rate > settings.identity_cb_max_failure_rate:
                run_record.circuit_breaker_triggered = True
                run_record.circuit_breaker_dimension = "failure_rate"

        # P1-7/P0-5：状态聚合分离 failed/blocked/partial/target_missing/
        # already_desired；as_blocked 不吞 failed；本窗结果与全量积压分别呈现。
        as_actual_updated = sum(
            1 for targets in as_target_results.values()
            if any(v == "success" for v in targets.values())
        )
        as_target_success = sum(1 for targets in as_target_results.values() for v in [targets.get("JHEMR"), targets.get("CDMS")] if v == "success")
        as_target_missing = sum(
            1 for targets in as_target_results.values()
            if any(v == "target_missing" for v in targets.values())
        )
        as_already_desired = sum(
            1 for targets in as_target_results.values()
            if all(v in {None, "already_desired"} for v in targets.values()) and targets
        )
        run_record.status = "success" if failed_count == 0 else "failed"
        if failed_count == 0 and (
            account_state_actions.get("truncated")
            or not source_complete
            or as_target_missing > 0
            or as_blocked > 0
        ):
            # P0-6/§13.5：来源不完整/截断/目标缺失/保护阻断不记普通 success
            # （partial），但其中仅 target_missing/blocked 不推高熔断。
            run_record.status = "partial"
        run_record.finished_at = _now()
        report_summary_account_state = {
            "rule_version": "dual_source_v1",
            "disable_persons": len(account_state_actions["disables"]),
            "enable_persons": len(account_state_actions["enables"]),
            "success": as_success,
            "partial": as_partial,
            "failed": as_failed,
            "skipped": as_skipped,
            "blocked": as_blocked,
            "actual_updated_persons": as_actual_updated,
            "target_success_actions": as_target_success,
            "target_missing_persons": as_target_missing,
            "already_desired_persons": as_already_desired,
            "blocked_unknown": account_state_actions.get("blocked_unknown", 0),
            "blocked_incomplete": account_state_actions.get("blocked_incomplete", 0),
            "blocked_no_person": account_state_actions.get("blocked_no_person", 0),
            "blocked_conflict": account_state_actions.get("blocked_conflict", 0),
            "blocked_protected": account_state_actions.get("blocked_protected", 0),
            "backlog_pending": account_state_actions.get("backlog_pending", 0),
            "backlog_unapproved": account_state_actions.get("backlog_unapproved", 0),
            "backlog_missing_retry": account_state_actions.get("backlog_missing_retry", 0),
            "missing_recovered": account_state_actions.get("missing_recovered", 0),
            "deferred_budget": account_state_actions.get("deferred_budget", 0),
            "unchanged": account_state_actions.get("unchanged", 0),
            "population": account_state_actions.get("population", 0),
            "scanned": account_state_actions.get("scanned", 0),
            "truncated": account_state_actions.get("truncated", False),
            "remaining": account_state_actions.get("remaining", 0),
            "window": as_window,
            "protection": account_state_actions.get("protection"),
            "enable_readiness": "closed_no_ownership_contract",
        }
        run_record.report_summary = {
            "run_mode": run_mode,
            "total": len(candidates),
            "success": success_count,
            "failed": failed_count,
            "skipped": skipped_count,
            "deactivate": len(deactivate_candidates),
            "deactivate_success": deactivate_success,
            "deactivate_failed": deactivate_failed,
            "deactivate_skipped": deactivate_skipped,
            "collection": collection_stats,
            "clock_health": clock_health_report,
            "candidate_filter": candidate_filter_stats,
            "account_state": report_summary_account_state,
        }

        # P0-6：来源不完整不得推进来源水位（截断/权限错误与完整快照可审计区分）。
        watermark_rows = candidates + deactivate_candidates
        if failed_count == 0 and source_complete and watermark_rows:
            candidate_wm = max_watermark(
                [
                    (datetime.fromisoformat(c["modified_time"]) if c.get("modified_time") else None,
                     compute_account_fingerprint(c.get("emp_no"), "HIS", settings.identity_hmac_key_ref))
                    for c in watermark_rows
                ]
            )
            advance_watermark(
                db,
                source_code="HIS",
                watermark_key="main_account_sync",
                candidate=candidate_wm,
                run_id=run_id,
                success=True,
                commit=False,
            )

        # Update circuit breakers
        if failed_count == 0:
            record_success(db, "nightly_cdms")
            record_success(db, "nightly_jhemr")
        else:
            record_failure(db, "nightly_cdms")
            record_failure(db, "nightly_jhemr")

        db.commit()
        return {
            "status": run_record.status,
            "run_id": run_id,
            "candidates": len(candidates),
            "deactivate": len(deactivate_candidates),
            "success": success_count,
            "failed": failed_count,
            "skipped": skipped_count,
            "success_count": success_count,
            "failed_count": failed_count,
            "skipped_count": skipped_count,
            # 186 v1.10 T59：runner/subtask 摘要与 run_record.report_summary
            # 同口径呈现模式与账号状态分段（redacted_summary 透传）。
            "run_mode": run_mode,
            "account_state": report_summary_account_state,
            "source_complete": source_complete,
            "clock_health": clock_health_report,
        }

    except Exception as exc:
        # Any exception after candidate calculation must also discard an
        # uncommitted watermark candidate; failed runs never advance it.
        from .data_masking import sanitize_text

        db.rollback()
        run_record.status = "failed"
        run_record.error_message = sanitize_text(
            f"{type(exc).__name__}: {exc}", limit=300
        )
        run_record.finished_at = _now()
        record_failure(db, "nightly_cdms")
        record_failure(db, "nightly_jhemr")
        db.commit()
        logger.exception("Nightly pipeline failed: %s", run_id)
        return {
            "status": "failed",
            "run_id": run_id,
            "error": sanitize_text(f"{type(exc).__name__}", limit=200),
        }

    finally:
        release_lock(db, lock_key)
        db.commit()

def _apply_cdms_target(db: Session, batch_id: str, emp_no: str, classification: str, dept_codes: list[str], fingerprint: str, *, reconcile_existing: bool = False, job_title: str | None = None) -> dict[str, Any]:
    """Apply CDMS target. Independent transaction. INSERT + column-whitelist UPDATE only."""
    role_mapping = _get_role_mapping(db, "CDMS", classification)
    if not role_mapping:
        return {"status": "failed", "error": "CDMS role mapping not configured"}

    idem_key = compute_idempotency_key(fingerprint, "CDMS", "account", "T_MSS_EMP_DICT", TEMPLATE_VERSION)
    # Only an ACTIVE relation is idempotent-skippable. A pending_reconcile row
    # means the write never succeeded, so retries must re-apply (upsert) it.
    existing_by_fp = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.target_system == "CDMS",
            IdentityManagedRelation.account_fingerprint == fingerprint,
            IdentityManagedRelation.status == "active",
        )
    )
    if existing_by_fp and not reconcile_existing:
        return {"status": "success", "note": "idempotent_skip"}
    existing = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.idempotency_key == idem_key,
            IdentityManagedRelation.status == "active",
        )
    )
    if existing and not reconcile_existing:
        return {"status": "success", "note": "idempotent_skip"}

    pending = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.idempotency_key == idem_key,
            IdentityManagedRelation.status == "pending_reconcile",
        )
    )
    if pending and not reconcile_existing and not check_write_gates(db)["all_passed"]:
        return {"status": "success", "note": "idempotent_skip"}

    # 112 B1/B2：写入门禁（fail-closed）。任一 gate 不过则登记
    # pending_reconcile，绝不触碰业务库。
    gates = check_write_gates(db)
    if not gates["all_passed"]:
        _register_managed(
            db, batch_id=batch_id, target_system="CDMS", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=None, target_table="T_MSS_EMP_DICT", action="insert_user",
            idem_key=idem_key, status="pending_reconcile",
        )
        failed_gates = [g["gate"] for g in gates["gates"] if not g["passed"]]
        return {
            "status": "success",
            "note": "pending_reconcile",
            "blocked_gates": failed_gates,
        }

    # Gates passed: invoke the white-listed executor bridge (Phase D path).
    from ..services.identity_sync_executor_bridge import execute_cdms_apply
    try:
        display_name = _display_name(db, emp_no)
    except RuntimeError as exc:
        _register_managed(
            db, batch_id=batch_id, target_system="CDMS", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=None, target_table="T_MSS_EMP_DICT", action="insert_user",
            idem_key=idem_key, status="pending_reconcile",
        )
        return {"status": "failed", "error": str(exc), "note": "display_name_unavailable"}
    primary_dept = dept_codes[0] if dept_codes else ""
    additional = dept_codes[1:] if len(dept_codes) > 1 else []
    result = execute_cdms_apply(
        emp_no=emp_no,
        display_name=display_name,
        classification=classification,
        primary_dept=primary_dept,
        additional_depts=additional,
        job_title=job_title,
    )
    if result.get("status") != "success":
        _register_managed(
            db, batch_id=batch_id, target_system="CDMS", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=None, target_table="T_MSS_EMP_DICT", action="insert_user",
            idem_key=idem_key, status="pending_reconcile",
        )
        return {"status": "failed", "error": result.get("error") or "cdms apply failed", "note": "bridge_failed"}

    # Readback: confirm target actually has the user before marking active.
    from ..services.identity_sync_executor_bridge import execute_cdms_readback
    readback = execute_cdms_readback(emp_no)
    if readback.get("error"):
        _register_managed(
            db, batch_id=batch_id, target_system="CDMS", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=None, target_table="T_MSS_EMP_DICT", action="insert_user",
            idem_key=idem_key, status="pending_reconcile",
        )
        return {"status": "failed", "error": f"cdms readback failed: {readback.get('error')}"}

    _register_managed(
        db, batch_id=batch_id, target_system="CDMS", fingerprint=fingerprint,
        emp_no=emp_no, classification=classification, dept_codes=dept_codes,
        role_code=None, target_table="T_MSS_EMP_DICT", action="insert_user",
        idem_key=idem_key, status="active",
    )
    return {"status": "success", "note": "applied_via_bridge"}

def _apply_jhemr_target(db: Session, batch_id: str, emp_no: str, classification: str, dept_codes: list[str], fingerprint: str, *, reconcile_existing: bool = False, job_title: str | None = None) -> dict[str, Any]:
    """Apply JHEMR target. Independent transaction. 6-table creation."""
    role_mapping = _get_role_mapping(db, "JHEMR", classification)
    if not role_mapping:
        return {"status": "failed", "error": "JHEMR role mapping not configured"}

    idem_key = compute_idempotency_key(fingerprint, "JHEMR", "account", "users", TEMPLATE_VERSION)
    # Only an ACTIVE relation is idempotent-skippable. A pending_reconcile row
    # means the write never succeeded, so retries must re-apply (upsert) it.
    existing_by_fp = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.target_system == "JHEMR",
            IdentityManagedRelation.account_fingerprint == fingerprint,
            IdentityManagedRelation.status == "active",
        )
    )
    if existing_by_fp and not reconcile_existing:
        return {"status": "success", "note": "idempotent_skip"}
    existing = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.idempotency_key == idem_key,
            IdentityManagedRelation.status == "active",
        )
    )
    if existing and not reconcile_existing:
        return {"status": "success", "note": "idempotent_skip"}


    pending = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.idempotency_key == idem_key,
            IdentityManagedRelation.status == "pending_reconcile",
        )
    )
    if pending and not reconcile_existing and not check_write_gates(db)["all_passed"]:
        return {"status": "success", "note": "idempotent_skip"}

    gates = check_write_gates(db)
    if not gates["all_passed"]:
        _register_managed(
            db, batch_id=batch_id, target_system="JHEMR", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=role_mapping["role_code"], target_table="users", action="create_user_full",
            idem_key=idem_key, status="pending_reconcile",
        )
        failed_gates = [g["gate"] for g in gates["gates"] if not g["passed"]]
        return {
            "status": "success",
            "note": "pending_reconcile",
            "blocked_gates": failed_gates,
        }

    from ..services.identity_sync_executor_bridge import execute_jhemr_apply
    try:
        display_name = _display_name(db, emp_no)
    except RuntimeError as exc:
        _register_managed(
            db, batch_id=batch_id, target_system="JHEMR", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=role_mapping["role_code"], target_table="users", action="create_user_full",
            idem_key=idem_key, status="pending_reconcile",
        )
        return {"status": "failed", "error": str(exc), "note": "display_name_unavailable"}
    primary_dept = dept_codes[0] if dept_codes else ""
    additional = dept_codes[1:] if len(dept_codes) > 1 else []
    result = execute_jhemr_apply(
        emp_no=emp_no,
        display_name=display_name,
        classification=classification,
        primary_dept=primary_dept,
        additional_depts=additional,
        job_title=job_title,
    )
    if result.get("status") != "success":
        _register_managed(
            db, batch_id=batch_id, target_system="JHEMR", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=role_mapping["role_code"], target_table="users", action="create_user_full",
            idem_key=idem_key, status="pending_reconcile",
        )
        return {"status": "failed", "error": result.get("error") or "jhemr apply failed", "note": "bridge_failed"}

    from ..services.identity_sync_executor_bridge import execute_jhemr_readback
    readback = execute_jhemr_readback(emp_no)
    if readback.get("error"):
        _register_managed(
            db, batch_id=batch_id, target_system="JHEMR", fingerprint=fingerprint,
            emp_no=emp_no, classification=classification, dept_codes=dept_codes,
            role_code=role_mapping["role_code"], target_table="users", action="create_user_full",
            idem_key=idem_key, status="pending_reconcile",
        )
        return {"status": "failed", "error": f"jhemr readback failed: {readback.get('error')}"}

    _register_managed(
        db, batch_id=batch_id, target_system="JHEMR", fingerprint=fingerprint,
        emp_no=emp_no, classification=classification, dept_codes=dept_codes,
        role_code=role_mapping["role_code"], target_table="users", action="create_user_full",
        idem_key=idem_key, status="active",
    )
    return {"status": "success", "note": "applied_via_bridge"}

def _readback_cdms_target(db: Session, batch_id: str, emp_no: str, fingerprint: str) -> dict[str, Any]:
    """Verify CDMS managed relation was registered correctly.

    In Phase B (no production writes), this verifies platform-side registration.
    In Phase D, the executor bridge performs actual target readback.
    """
    managed = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.batch_id == batch_id,
            IdentityManagedRelation.target_system == "CDMS",
            IdentityManagedRelation.account_fingerprint == fingerprint,
        )
    )
    if managed is None:
        return {"consistent": False, "reason": "managed_relation_missing"}
    if managed.status == "pending_reconcile":
        return {"consistent": True, "note": "pending_reconcile_expected_in_phase_b"}
    return {"consistent": True}

def _readback_jhemr_target(db: Session, batch_id: str, emp_no: str, fingerprint: str) -> dict[str, Any]:
    """Verify JHEMR managed relation was registered correctly.

    In Phase B (no production writes), this verifies platform-side registration.
    In Phase D, the executor bridge performs actual target readback via
    execute_jhemr_readback() which snapshots all 6 tables.
    """
    managed = db.scalar(
        select(IdentityManagedRelation).where(
            IdentityManagedRelation.batch_id == batch_id,
            IdentityManagedRelation.target_system == "JHEMR",
            IdentityManagedRelation.account_fingerprint == fingerprint,
        )
    )
    if managed is None:
        return {"consistent": False, "reason": "managed_relation_missing"}
    if managed.status == "pending_reconcile":
        return {"consistent": True, "note": "pending_reconcile_expected_in_phase_b"}
    return {"consistent": True}

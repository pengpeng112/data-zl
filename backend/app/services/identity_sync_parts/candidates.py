# -*- coding: utf-8 -*-
"""identity_sync_parts.candidates：夜间/停用/账号状态候选采集与分类（215 Day5 拆分自 identity_sync_orchestrator）。

实现自 identity_sync_orchestrator 机械抽取（方法体零改动）；门面全量重导出。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.identity import IdentityPerson, IdentityPersonSource
from ...models.identity_sync import (
    IdentityProtectedAccount,
    IdentityManagedRelation,
    IdentityAccountStateDecision,
    IdentityAccountStateAttempt,
)
from ...services.identity_hmac import (
    compute_account_fingerprint,
)
from ...services.identity_watermark import get_watermark, window_start
from ...services.identity_time import (
    as_aware as _as_aware,
    is_after_modified_watermark as _is_after_modified_watermark,
)
from ...services.identity_sync_action_gate import (
    current_run_mode,
    approved_disable_persons,
    get_or_open_window,
    protection_mapping_report,
    reserve_window_slot,
    window_reservation_status,
    IdentityWindowBudget,
)

from .foundation import _mask_emp_no, _now
from .classify import _get_person_depts

logger = logging.getLogger(__name__)



SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"

# P0（2026-12-12，227 阶段A）：适配器已锁/已启用幂等跳过可能返回
# already_locked / already_unlocked / already_active，与 already_desired 同属
# "已达标幂等完成"，必须计入 done_targets，防止头部已锁账号反复占满窗口
# 预算饿死后续积压（两适配器返回值契约有单测锁定，仅在此扩展消费集合）。
_ALREADY_DESIRED_REASONS = frozenset({
    "already_desired",
    "already_locked",
    "already_unlocked",
    "already_active",
})


def _modified_employee_times(db: Session) -> dict[str, datetime]:
    """HIS SYS_EMPLOYEE rows whose MODIFIEDTIME is after the main watermark."""
    from datetime import datetime as _dt
    modified_since_raw = getattr(settings, "identity_sync_modified_since", None)
    modified_since = _as_aware(_dt.fromisoformat(
        modified_since_raw if isinstance(modified_since_raw, str) else "2026-08-04T00:00:00"
    ))
    main_watermark = get_watermark(db, source_code="HIS", watermark_key="main_account_sync")
    if main_watermark.create_date is not None:
        modified_since = window_start(main_watermark) or modified_since
    source_rows = db.scalars(select(IdentityPersonSource).where(
        IdentityPersonSource.source_table == "FXHIS.SYS_EMPLOYEE",
    )).all()
    modified_by_code: dict[str, datetime] = {}
    for source in source_rows:
        raw = source.raw_data or {}
        value = raw.get("MODIFIEDTIME") or raw.get("modifiedtime")
        if not value or not source.person_code:
            continue
        try:
            parsed = _dt.fromisoformat(str(value))
        except ValueError:
            continue
        source_tie_key = compute_account_fingerprint(source.person_code, "HIS", settings.identity_hmac_key_ref)
        if _is_after_modified_watermark(
            parsed,
            modified_since,
            source_tie_key,
            main_watermark.employee_key,
        ):
            modified_by_code[source.person_code] = parsed
    return modified_by_code

def _active_candidate_activity_times(db: Session) -> dict[str, datetime]:
    """Active-person activity timestamps for nightly candidates.

    Unlike ``_modified_employee_times`` (MODIFIEDTIME only, kept for the
    deactivate stream), this considers the max of MODIFIEDTIME, CREATEDTIME
    and IdentityPerson.source_create_date (STAFF_DICT.CREATE_DATE).  This
    covers new active staff whose SYS_EMPLOYEE.MODIFIEDTIME is NULL or older
    than the watermark.
    """
    from datetime import datetime as _dt
    modified_since_raw = getattr(settings, "identity_sync_modified_since", None)
    modified_since = _as_aware(_dt.fromisoformat(
        modified_since_raw if isinstance(modified_since_raw, str) else "2026-08-04T00:00:00"
    ))
    main_watermark = get_watermark(db, source_code="HIS", watermark_key="main_account_sync")
    if main_watermark.create_date is not None:
        modified_since = window_start(main_watermark) or modified_since
    source_rows = db.scalars(select(IdentityPersonSource).where(
        IdentityPersonSource.source_table == "FXHIS.SYS_EMPLOYEE",
    )).all()
    if not source_rows:
        return {}
    raw_by_code: dict[str, dict[str, Any]] = {
        source.person_code: (source.raw_data or {})
        for source in source_rows
        if source.person_code
    }
    create_date_by_code: dict[str, datetime] = {}
    for person in db.scalars(select(IdentityPerson).where(
        IdentityPerson.person_code.is_not(None),
    )).all():
        parsed_create = _as_aware(person.source_create_date)
        if parsed_create is not None and person.person_code:
            create_date_by_code[person.person_code] = parsed_create
    activity_by_code: dict[str, datetime] = {}
    for person_code in set(raw_by_code.keys()) | set(create_date_by_code.keys()):
        raw = raw_by_code.get(person_code) or {}
        timestamps: list[datetime] = []
        for key in ("MODIFIEDTIME", "modifiedtime", "CREATEDTIME", "createdtime"):
            value = raw.get(key)
            if not value:
                continue
            try:
                parsed = _as_aware(_dt.fromisoformat(str(value)))
            except (TypeError, ValueError):
                continue
            if parsed is not None:
                timestamps.append(parsed)
        source_create = create_date_by_code.get(person_code)
        if source_create is not None:
            timestamps.append(source_create)
        if not timestamps:
            continue
        effective_ts = max(timestamps)
        if effective_ts < MANAGED_SINCE:
            continue
        source_tie_key = compute_account_fingerprint(person_code, "HIS", settings.identity_hmac_key_ref)
        if _is_after_modified_watermark(
            effective_ts,
            modified_since,
            source_tie_key,
            main_watermark.employee_key,
        ):
            activity_by_code[person_code] = effective_ts
    return activity_by_code

def select_nightly_candidates(db: Session, *, filter_stats: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """Select all eligible candidates for nightly sync.

    Rules (plan 107 section 4):
    - doctor/nurse/pharmacist only
    - status active
    - classification unique (no conflict)
    - primary dept valid
    - create_date >= managed_since
    - not in protected list
    - not outsource/management/conflict/status_conflict/master_data_missing

    186 v1.10 P0-5：enforce=true 时每个候选必须有当前规则、来源完整的最新
    决策；缺失/不完整按 blocked 计数（不静默继续旧规则放行）。
    """
    modified_by_code = _active_candidate_activity_times(db)

    persons = db.scalars(
        select(IdentityPerson).where(
            IdentityPerson.employment_status == "active",
            IdentityPerson.classification.in_(list(ELIGIBLE_CLASSIFICATIONS)),
        ).order_by(
            IdentityPerson.source_create_date.asc(),
            IdentityPerson.person_code.asc(),
        )
    ).all()

    # 186 §4.6.4-9：保护匹配按 (target_system, account_id) 二元键 + 人员级
    # 保守默认（任一实际关联目标受保护 → 整人不自动变更）。
    protected_pairs = _protected_target_accounts(db)
    # 186 I2：双来源判定过滤——desired=disabled 整人排除（防 create/align
    # 隐式重新启用）；desired=unknown 的未纳管人员不新建账号（两来源未证
    # 实双启用零新建）；已纳管 unknown 允许例行 align（不改账号状态）。
    # P0-5：enforce=true 时决策缺失或 source_complete=false → 计数并排除。
    dual_decisions = _latest_decisions_by_person(db) if settings.identity_dual_source_enforce else {}
    if dual_decisions:
        managed_fps = {
            row for row in db.scalars(select(IdentityManagedRelation.account_fingerprint)).all() if row
        }
    else:
        managed_fps = set()

    candidates = []
    for person in persons:
        emp_no = person.person_code
        if not emp_no:
            continue
        if modified_by_code:
            if emp_no not in modified_by_code:
                continue
        elif (
            not person.source_create_date
            or _as_aware(person.source_create_date) < MANAGED_SINCE
        ):
            continue
        if person.conflict_flag:
            continue
        protected_now, _hits = _person_is_protected(protected_pairs, emp_no)
        if protected_now:
            continue
        if dual_decisions:
            decision = dual_decisions.get(emp_no)
            if decision is None:
                if filter_stats is not None:
                    filter_stats["blocked_no_decision"] = filter_stats.get("blocked_no_decision", 0) + 1
                continue
            if not decision.source_complete:
                if filter_stats is not None:
                    filter_stats["blocked_incomplete"] = filter_stats.get("blocked_incomplete", 0) + 1
                continue
            if decision.desired_state == "disabled":
                continue
            if decision.desired_state == "unknown":
                person_managed = (
                    compute_account_fingerprint(emp_no, "CDMS", settings.identity_hmac_key_ref) in managed_fps
                    or compute_account_fingerprint(emp_no, "JHEMR", settings.identity_hmac_key_ref) in managed_fps
                )
                if not person_managed:
                    continue
        primary_dept, additional_depts = _get_person_depts(db, emp_no, person.classification)
        if not primary_dept:
            continue
        candidates.append({
            "emp_no": emp_no,
            "emp_no_masked": _mask_emp_no(emp_no),
            "classification": person.classification,
            "primary_dept": primary_dept,
            "dept_codes": [primary_dept] + additional_depts,
            "create_date": person.source_create_date.isoformat() if person.source_create_date else None,
            "modified_time": modified_by_code[emp_no].isoformat() if emp_no in modified_by_code else None,
            "job_title": person.job_title,
        })

    return candidates

def select_deactivate_candidates(db: Session) -> list[dict[str, Any]]:
    """HIS-disabled employees in the current MODIFIEDTIME increment.

    Only the increment is processed so historical inactive accounts are not
    bulk-locked. Protected and status-conflict rows stay out. JHEMR existence
    is checked at apply time.
    """
    modified_by_code = _modified_employee_times(db)
    if not modified_by_code:
        return []
    protected_pairs = _protected_target_accounts(db)
    persons = db.scalars(
        select(IdentityPerson).where(
            IdentityPerson.employment_status == "inactive",
            IdentityPerson.person_code.in_(list(modified_by_code.keys())),
        )
    ).all()
    candidates = []
    for person in persons:
        emp_no = person.person_code
        if not emp_no:
            continue
        protected_now, _hits = _person_is_protected(protected_pairs, emp_no)
        if protected_now:
            continue
        if person.employment_status != "inactive":
            continue
        if person.conflict_flag:
            continue
        candidates.append({
            "emp_no": emp_no,
            "emp_no_masked": _mask_emp_no(emp_no),
            "classification": person.classification,
            "modified_time": modified_by_code[emp_no].isoformat() if emp_no in modified_by_code else None,
        })
    return candidates

def _latest_decisions_by_person(
    db: Session, *, captured_since: datetime | None = None
) -> dict[str, IdentityAccountStateDecision]:
    """Latest dual-source decision per person (dual_source_v1).

    186 v1.10 P0-5：``captured_since`` 提供时只保留本轮采集写入的决策
    （persist 复用行时会刷新 captured_at），防止夜跑静默复用旧决策。
    """
    rows = db.scalars(
        select(IdentityAccountStateDecision).where(
            IdentityAccountStateDecision.rule_version == "dual_source_v1",
        ).order_by(
            IdentityAccountStateDecision.created_at.asc(),
            IdentityAccountStateDecision.id.asc(),
        )
    ).all()
    latest: dict[str, IdentityAccountStateDecision] = {}
    for row in rows:
        if captured_since is not None and row.captured_at is not None:
            captured = _as_aware(row.captured_at)
            if captured < captured_since:
                continue
        latest[row.person_code] = row
    return latest

def _protected_target_accounts(db: Session) -> set[tuple[str, str]]:
    """(target_system, account_id) pairs from the protection registry.

    保留旧签名供既有回归读取；P0-7 判定请用 gate.person_is_protected
    （HMAC 候选法，不依赖"目标账号恒等于工号"假设）。
    """
    rows = db.scalars(select(IdentityProtectedAccount)).all()
    return {
        (str(row.target_system or "").upper(), str(row.account_id or ""))
        for row in rows
        if row.target_system and row.account_id
    }

def _person_is_protected(protected_pairs: set[tuple[str, str]], emp_no: str) -> tuple[bool, list[str]]:
    """Person-level protection (legacy pair-based check, kept for old tests)."""
    hits = [target for target, account in protected_pairs if account == emp_no and target in {"JHEMR", "CDMS"}]
    return (len(hits) > 0, hits)

def _account_state_actions_enabled() -> bool:
    """P0-1/P0-19：enforce=false 或 run_mode=observe 时不产生任何动作。"""
    if not settings.identity_dual_source_enforce:
        return False
    return current_run_mode() in {"disable_only", "full"}

def _latest_attempt(
    db: Session, *, fingerprint: str, action: str, rule_version: str
) -> IdentityAccountStateAttempt | None:
    return db.scalar(
        select(IdentityAccountStateAttempt).where(
            IdentityAccountStateAttempt.target_account_fingerprint == fingerprint,
            IdentityAccountStateAttempt.action == action,
            IdentityAccountStateAttempt.rule_version == rule_version,
        ).order_by(IdentityAccountStateAttempt.id.desc())
    )

def _missing_retry_targets(
    db: Session,
    person_code: str,
    decision: IdentityAccountStateDecision,
    fp_by_target: dict[str, str],
) -> set[str]:
    """该人员当前转换序内『因目标缺失而 skipped』的目标集合。"""
    missing: set[str] = set()
    for target, fp in fp_by_target.items():
        attempt = _latest_attempt(db, fingerprint=fp, action="disable", rule_version=decision.rule_version)
        if (
            attempt is not None
            and attempt.transition_seq == decision.transition_seq
            and attempt.status == "skipped"
            and attempt.reason_code == "target_missing"
        ):
            missing.add(target)
    return missing

def select_account_state_actions(
    db: Session,
    *,
    run_id: str | None = None,
    captured_since: datetime | None = None,
    window: IdentityWindowBudget | None = None,
    reserve_budget: bool = True,
) -> dict[str, Any]:
    """186 v1.10：双来源账号启停动作选择（P0-1/3/5/7/8/19/20 重写）。

    - P0-1：enforce=false / run_mode=observe → 零动作（population 统计保留，
      决策采集不受影响）。
    - P0-3：run 内分页续跑，总量上限 identity_account_state_total_cap；
      超出才 truncated=True 并报 remaining。
    - P0-5：决策缺失/来源不完整/无人员主档/冲突人员逐类计数，不静默跳过。
    - P0-8：target_missing 不计入 done_targets（保留待补偿重试）。
    - P0-19：disable 逐对象必须属于批准范围（冻结 pilot/baseline 名单）。
    - P0-20：本窗预算（≤identity_window_max_persons 唯一人员）与全体积压
      分开；阈值判定消费本窗计划集，积压单列不隐去。
    """
    batch_limit = max(1, int(getattr(settings, "identity_account_state_batch_limit", 2000)))
    total_cap = max(batch_limit, int(getattr(settings, "identity_account_state_total_cap", 5000)))

    decisions = _latest_decisions_by_person(db)
    population = len(decisions)
    result_base = {
        "disables": [],
        "enables": [],
        "population": population,
        "scanned": 0,
        "truncated": False,
        "remaining": 0,
        "blocked_unknown": 0,
        "blocked_no_decision": 0,
        "blocked_incomplete": 0,
        "blocked_no_person": 0,
        "blocked_conflict": 0,
        "blocked_protected": 0,
        "backlog_pending": 0,
        "backlog_unapproved": 0,
        "deferred_budget": 0,
        "unchanged": 0,
        "run_mode": current_run_mode(),
        "enforce": bool(settings.identity_dual_source_enforce),
        "protection": protection_mapping_report(db),
    }

    if not _account_state_actions_enabled():
        # P0-1：采集/决策照常；动作与熔断统计为零。
        return result_base

    mode = current_run_mode()
    protected_pairs = _protected_target_accounts(db)
    person_by_code = {
        p.person_code: p
        for p in db.scalars(select(IdentityPerson)).all()
        if p.person_code
    }
    approved = approved_disable_persons(db)

    pending_disables: list[dict[str, Any]] = []  # 批准范围内、待本窗执行
    missing_pool: list[dict[str, Any]] = []      # 仅剩 target_missing 的重试池
    enables: list[dict[str, Any]] = []
    scanned = 0
    truncated = False

    for person_code in sorted(decisions):
        if scanned >= total_cap:
            truncated = True
            break
        scanned += 1
        decision = decisions[person_code]
        if not decision.source_complete:
            result_base["blocked_incomplete"] += 1
            continue
        if decision.desired_state not in {"enabled", "disabled"} or not decision.execution_allowed:
            result_base["blocked_unknown"] += 1
            continue
        person = person_by_code.get(person_code)
        if person is None:
            result_base["blocked_no_person"] += 1
            continue
        protected, _hits = _person_is_protected(protected_pairs, person_code)
        if protected:
            result_base["blocked_protected"] += 1
            continue
        if person.conflict_flag:
            result_base["blocked_conflict"] += 1
            continue

        action = "disable" if decision.desired_state == "disabled" else "enable"

        if action == "enable":
            if mode != "full":
                # P0-19：disable_only 不计划 enable；生产 full 不开放。
                result_base["unchanged"] += 1
                continue
            has_disable_evidence = db.scalar(
                select(func.count()).select_from(IdentityAccountStateAttempt).where(
                    IdentityAccountStateAttempt.person_code == person_code,
                    IdentityAccountStateAttempt.action == "disable",
                    IdentityAccountStateAttempt.status == "executed",
                )
            )
            if not has_disable_evidence:
                result_base["unchanged"] += 1
                continue

        fp_by_target = {
            "JHEMR": compute_account_fingerprint(person_code, "JHEMR", settings.identity_hmac_key_ref),
            "CDMS": compute_account_fingerprint(person_code, "CDMS", settings.identity_hmac_key_ref),
        }
        done_targets: set[str] = set()
        retry_targets: set[str] = set()
        for target, fp in fp_by_target.items():
            attempt = _latest_attempt(db, fingerprint=fp, action=action, rule_version=decision.rule_version)
            if attempt is None:
                continue
            if attempt.transition_seq == decision.transition_seq:
                if attempt.status == "executed":
                    done_targets.add(target)
                elif attempt.status == "skipped" and attempt.reason_code in _ALREADY_DESIRED_REASONS:
                    # P0-8/227：已达标幂等跳过（含 already_locked/already_unlocked/
                    # already_active）算 done；target_missing 不算（重试）。
                    done_targets.add(target)
                elif attempt.status in {"failed", "pending_reconcile", "planned", "skipped"}:
                    retry_targets.add(target)
        if done_targets and action == "disable" and getattr(settings, "identity_drift_readback_enabled", False):
            # P0-20/T57：同代已 executed 的目标限量只读回读验证实际状态；
            # 漂移（如人工改回启用）记 drift_detected 并重新规划，不以历史
            # 成功冒充当前状态。回读失败按 readback_failed 计数，不推断。
            from ...services.identity_sync_action_gate import read_target_account_state

            if result_base.get("readback_used", 0) < max(0, int(getattr(settings, "identity_drift_readback_limit", 25))):
                drifted: set[str] = set()
                for target in sorted(done_targets):
                    state = read_target_account_state(target, person_code)
                    result_base["readback_used"] = result_base.get("readback_used", 0) + 1
                    if state is None:
                        result_base["readback_failed"] = result_base.get("readback_failed", 0) + 1
                        continue
                    raw = state.get("account_status", state.get("fuserstate"))
                    normalized = str(raw).strip() if raw is not None else None
                    wants = "8" if target == "JHEMR" else "1"
                    if normalized is not None and normalized != wants:
                        drifted.add(target)
                if drifted:
                    result_base["drift_detected"] = result_base.get("drift_detected", 0) + 1
                    done_targets -= drifted
                    retry_targets |= drifted
        if done_targets >= {"JHEMR", "CDMS"}:
            result_base["unchanged"] += 1
            continue

        entry = {
            "person_code": person_code,
            "emp_no_masked": _mask_emp_no(person_code),
            "desired_state": decision.desired_state,
            "action": action,
            "transition_seq": decision.transition_seq,
            "decision_id": decision.id,
            "rule_version": decision.rule_version,
            "decision_reason": decision.decision_reason,
            "employee_state": decision.employee_state,
            "user_state": decision.user_state,
            "done_targets": sorted(done_targets),
            "retry_targets": sorted(retry_targets),
        }
        if action == "enable":
            enables.append(entry)
            continue

        # P0-19：disable 逐对象批准范围（token 不是名单）。
        if person_code not in approved:
            result_base["backlog_unapproved"] += 1
            continue
        # §13.5 反饥饿：剩余工作全为 target_missing 的人员不占本窗名额，
        # 进入 missing 探测池（目标重新出现才回到队列），否则头部缺失对象
        # 会每窗吃掉名额饿死后续 211 人。
        if retry_targets and not (set(retry_targets) - _missing_retry_targets(
            db, person_code, decision, fp_by_target
        )):
            missing_pool.append(entry)
            continue
        entry["scope"] = approved[person_code]
        pending_disables.append(entry)

    # §13.5 反饥饿：missing 池限量只读探测（目标重现→回归队列；仍缺→单列
    # backlog_missing_retry，不占名额不饿死队列）。
    result_base["backlog_missing_retry"] = 0
    result_base["missing_recovered"] = 0
    if missing_pool and getattr(settings, "identity_drift_readback_enabled", False):
        from ...services.identity_sync_action_gate import read_target_account_state

        probe_budget = max(0, int(getattr(settings, "identity_missing_probe_limit", 10)))
        # 227 阶段A：固定取前 probe_budget 个会让池尾永不探测。改为按自然日序
        # 确定性轮转窗口（零 DB 迁移），逐日推进起点，两天即可覆盖全池。
        pool_len = len(missing_pool)
        if probe_budget > 0 and pool_len > probe_budget:
            start = (_now().toordinal() * probe_budget) % pool_len
            probe_slice = [missing_pool[(start + i) % pool_len] for i in range(probe_budget)]
        else:
            probe_slice = missing_pool[:probe_budget]
        for entry in probe_slice:
            person_code = entry["person_code"]
            for target in entry["retry_targets"]:
                state = read_target_account_state(target, person_code)
                result_base["readback_used"] = result_base.get("readback_used", 0) + 1
                if state is None:
                    continue
                if target not in entry["done_targets"]:
                    entry.setdefault("recovered_targets", []).append(target)
        for entry in probe_slice:
            if entry.get("recovered_targets"):
                entry["scope"] = approved[entry["person_code"]]
                pending_disables.append(entry)
                result_base["missing_recovered"] += 1
            else:
                result_base["backlog_missing_retry"] += 1
        # 守恒：backlog_missing_retry + missing_recovered == len(missing_pool)
        result_base["backlog_missing_retry"] += max(0, pool_len - len(probe_slice))
    else:
        result_base["backlog_missing_retry"] = len(missing_pool)

    # P0-20：完整观察人口与动作预算分开；本窗 ≤ identity_window_max_persons。
    disables: list[dict[str, Any]] = []
    active_window = window or get_or_open_window(
        db, approval_ref=(settings.identity_phase_d_approval_version or "").strip()
    )
    for entry in pending_disables:
        if len(disables) >= active_window.limit_persons:
            result_base["deferred_budget"] += 1
            continue
        if reserve_budget:
            outcome = reserve_window_slot(
                db, window=active_window, person_code=entry["person_code"],
                action="disable", run_id=run_id,
            )
            if outcome == "full":
                result_base["deferred_budget"] += 1
                continue
        disables.append(entry)
    result_base["backlog_pending"] = len(pending_disables) - len(disables)

    result_base["disables"] = disables
    result_base["enables"] = enables
    result_base["scanned"] = scanned
    result_base["truncated"] = truncated
    result_base["remaining"] = max(0, population - scanned)
    result_base["window"] = {
        "window_key": active_window.window_key,
        "limit_persons": active_window.limit_persons,
        **window_reservation_status(db, active_window),
    }
    return result_base

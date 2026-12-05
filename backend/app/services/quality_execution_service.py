"""207 A2/A3: 质量执行链领域服务——持久运行单、受控执行、六态观测、可信复测。

职责边界（207 §4）：
  - 数据库持久任务为事实源；HTTP 只创建/查询运行单，不在请求里跑长 SQL
    （隔离/本地演示的 inline 模式除外，由 settings 显式开启）；
  - worker 侧只读执行检测器（quality_rule SQL / 平台元数据规则 / probe 映射 SQL），
    源访问复用 quality_sql_runner（只读校验 + 脱敏 + 错误净化），不新增直连；
  - 每个子运行（检测器）独立留证：观测六态 + attempt 幂等键 + 租约/围栏；
  - 复测结论与状态推进同事务；幂等（重复回调不重复计数/建单/通知）。

执行层区分"运行是否成功"与"数据是否通过"：
  run.status 表达执行生命周期；数据结论在 result_summary.status 与观测六态中。

215 Day5 拆分说明：
  实现移至 quality_execution_parts/*（constants/clock/errors/scope_window/revision/
  preflight/runlifecycle/executors/aggregation/notifications/scheduling）。
  本文件保留：①执行/复测关键编排（execute_claimed_run、evaluate_trusted_recheck、
  process_inline）；②旧命名空间全量兼容重导出（含 qgs、EXECUTOR_REGISTRY 等测试
  patch 靶点——同一对象身份，monkeypatch.setattr/setitem 对新旧调用链均生效）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings  # noqa: F401  # 兼容旧命名空间
from ..models.quality_governance import (  # noqa: F401  # 兼容旧命名空间
    QualityControl,
    QualityControlDetector,
    QualityControlRevision,
    QualityIssue,
    QualityIssueEvent,
    QualityNotification,
    QualityObservation,
    QualityRun,
)
from . import quality_governance_service as qgs  # noqa: F401  # patch 靶点（模块对象）
from .quality_execution_parts.aggregation import (  # noqa: F401
    _add_run_event,
    _aggregate_parent,
    _apply_recheck_outcome,
    _bump_issue,
    _finish_child,
)
from .quality_execution_parts.clock import _now  # noqa: F401
from .quality_execution_parts.constants import (  # noqa: F401
    NOTIFY_POOL_RECIPIENT,
    RECHECK_POLICIES,
    RECHECK_SUBSTATUSES,
    RETRYABLE_ERROR_CODES,
    RUN_ACTIVE_STATUSES,
    RUN_STATUSES,
    RUN_TERMINAL_STATUSES,
    VERIFICATION_POLICIES,
    WORKER_ACTOR,
)
from .quality_execution_parts.errors import (  # noqa: F401
    RunBlockedError,
    RunStateError,
    RunValidationError,
)
from .quality_execution_parts.executors import (  # noqa: F401
    EXECUTOR_REGISTRY,
    DetectorOutcome,
    _comparator_failed,
    _default_executor,
    _execute_cross_source,
    _execute_probe_mapping,
    _execute_quality_rule_metadata,
    _execute_quality_rule_sql,
    _execute_value_domain,
    _outcome_from_sql_result,
    resolve_executor,
)
from .quality_execution_parts.notifications import (  # noqa: F401
    _is_overdue,
    create_notification,
    scan_due_notifications,
)
from .quality_execution_parts.preflight import (  # noqa: F401
    PreflightReport,
    _detector_preflight,
    preflight_control,
)
from .quality_execution_parts.revision import (  # noqa: F401
    _CONTROL_SNAPSHOT_FIELDS,
    _jsonable,
    ensure_revision,
)
from .quality_execution_parts.runlifecycle import (  # noqa: F401
    _default_budget,
    _new_run_code,
    cancel_run,
    claim_next_run,
    create_run,
    heartbeat_run,
    retry_run,
)
from .quality_execution_parts.scheduling import (  # noqa: F401
    _next_cron_fire,
    enqueue_due_scheduled_runs,
    promote_waiting_runs,
)
from .quality_execution_parts.scope_window import (  # noqa: F401
    _control_allowed_hours,
    compute_scope_key,
    control_scope_parts,
    next_window_at,
    now_in_window,
    parse_allowed_hours,
)

# ─────────────────────────────────────────────────────────────────────────
# 子运行执行 → 六态观测 → 父运行归并/复测结论（同事务）
# ─────────────────────────────────────────────────────────────────────────

def execute_claimed_run(
    db: Session, run: QualityRun, *, worker_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """执行一个已领取的子运行：检测器→观测→子状态→（末子触发）父归并+复测结论。

    全程单事务；调用方 commit。观测幂等键 run_key=f"qr:{run.id}:{run.attempt}"。
    """
    now = now or _now()
    owner = worker_id or run.lease_owner or WORKER_ACTOR
    if run.status != "running":
        raise RunStateError(f"运行单 {run.run_code} 状态 {run.status}，非 running 不能执行")
    if run.lease_owner and worker_id and run.lease_owner != worker_id:
        raise RunStateError(f"租约不属于当前 worker（{worker_id} != {run.lease_owner}）")
    my_attempt = run.attempt

    # 协作取消：执行前检查
    if (run.cancel_requested or "") == "true":
        _finish_child(db, run, "cancelled", now=now, reason="执行前取消")
        _aggregate_parent(db, run.parent_run_id, now=now)
        return {"run_id": run.id, "status": "cancelled", "observed": False}

    control = db.get(QualityControl, run.control_id)
    revision = db.get(QualityControlRevision, run.revision_id) if run.revision_id else None
    if control is None:
        _finish_child(db, run, "blocked", now=now, error_code="CONTROL_GONE",
                      error_message_sanitized="清单已删除")
        _aggregate_parent(db, run.parent_run_id, now=now)
        return {"run_id": run.id, "status": "blocked", "observed": False}
    if revision is None:
        revision = ensure_revision(db, control)

    run.heartbeat_at = now
    executor = resolve_executor(run.detector_kind)
    if executor is None:
        outcome = DetectorOutcome("blocked", error_code="NO_EXECUTOR",
                                  error_message_sanitized=f"{run.detector_kind} 来源无平台执行器")
    else:
        try:
            outcome = executor(db, control, revision, run)
            if outcome.status not in qgs.OBSERVATION_RESULTS:
                outcome = DetectorOutcome("error", error_code="BAD_OUTCOME",
                                          error_message_sanitized=f"执行器返回非法状态 {outcome.status}")
        except Exception as exc:  # 执行器异常一律 ERROR，绝不 PASS
            from .data_masking import sanitize_text

            outcome = DetectorOutcome("error", error_code="EXECUTOR_ERROR",
                                      error_message_sanitized=sanitize_text(f"{type(exc).__name__}: {exc}", limit=400))
    run.heartbeat_at = _now()

    # 可信自动观测（source_kind=quality_run 仅此通道产生）
    obs_result: dict[str, Any] | None = None
    if outcome.status != "cancelled":
        try:
            obs_result = qgs.apply_observation(
                db,
                control_id=control.id,
                detector_id=run.detector_id,
                control_version=revision.version,
                run_key=f"qr:{run.id}:{my_attempt}",
                scope_key=run.scope_key or revision.object_key or control.object_key or "unknown",
                result_status=outcome.status,
                window_start=run.window_start,
                window_end=run.window_end,
                metric_value=outcome.metric_value,
                metric_unit=outcome.metric_unit,
                threshold_snapshot={
                    "comparator": control.comparator,
                    "threshold_value": float(control.threshold_value)
                    if control.threshold_value is not None else None,
                    **({"value_domain": outcome.extra["domain_snapshot"]}
                       if outcome.extra.get("domain_snapshot") else {}),
                },
                control_definition_snapshot=revision.definition_snapshot,
                numerator=outcome.numerator,
                denominator=outcome.denominator,
                source_kind="quality_run",
                source_record_ref=f"asset_quality_runs:{run.id}",
                evidence_digest=outcome.evidence_digest,
                evidence_ref=f"quality_run:{run.run_code}",
                historical_precision="exact",
                error_code=outcome.error_code,
                error_message_sanitized=outcome.error_message_sanitized,
                actor=WORKER_ACTOR,
                correlation_id=f"run:{run.id}",
                observation_time=now,
            )
        except Exception as exc:
            # 观测写入失败：运行失败，绝不静默吞掉（T33）
            _finish_child(db, run, "failed", now=now, error_code="OBSERVATION_WRITE_FAILED",
                          error_message_sanitized=f"{type(exc).__name__}: {exc}"[:400])
            _aggregate_parent(db, run.parent_run_id, now=now)
            return {"run_id": run.id, "status": "failed", "observed": False,
                    "error": "observation_write_failed"}

    # 子运行终态映射：数据 pass/fail/no_data/blocked → 执行成功（succeeded）；
    # error → 视重试策略退避重试或 failed；skipped → succeeded（结论=skipped）。
    data_status = outcome.status
    summary = {"status": data_status, "metric_value": outcome.metric_value,
               "numerator": outcome.numerator, "denominator": outcome.denominator,
               "metric_unit": outcome.metric_unit, "error_code": outcome.error_code,
               "error_message_sanitized": outcome.error_message_sanitized,
               "attempt": my_attempt, "worker": owner}
    if data_status == "error":
        if outcome.error_code in RETRYABLE_ERROR_CODES and run.attempt < (run.max_attempts or 1):
            backoff = min(30 * (2 ** (run.attempt - 1)), 300)
            run.status = "queued"
            run.next_window_at = now + timedelta(seconds=backoff)
            run.result_summary = summary
            run.updated_at = now
            db.flush()
            return {"run_id": run.id, "status": "queued_retry", "observed": True,
                    "retry_in_s": backoff}
        _finish_child(db, run, "failed", now=now, error_code=outcome.error_code,
                      error_message_sanitized=outcome.error_message_sanitized, summary=summary)
    else:
        child_status = "blocked" if data_status == "blocked" else "succeeded"
        _finish_child(db, run, child_status, now=now, summary=summary)

    _aggregate_parent(db, run.parent_run_id, now=now)
    result = {"run_id": run.id, "status": data_status, "run_status": run.status, "observed": True}
    if obs_result:
        result["observation"] = obs_result
    return result


# ─────────────────────────────────────────────────────────────────────────
# 可信复测证据校验（F03；关闭前的强校验）
# ─────────────────────────────────────────────────────────────────────────

def evaluate_trusted_recheck(
    db: Session, issue: QualityIssue, *, now: datetime | None = None,
) -> tuple[bool, list[str], dict[str, Any]]:
    """校验本问题当前是否具备可信自动复测通过证据。

    返回 (ok, errors, evidence)。policy=manual 的问题不做自动证据要求（人工
    验证路径仍需说明与观察引用，由 verify 命令层约束）。
    """
    now = now or _now()
    if issue.control_id is None:
        return True, [], {"kind": "manual_no_control"}
    control = db.get(QualityControl, issue.control_id)
    if control is None:
        return True, [], {"kind": "manual_no_control"}
    if (control.verification_policy or "manual") == "manual":
        return True, [], {"kind": "manual_policy"}
    errors: list[str] = []
    evidence: dict[str, Any] = {"kind": "auto_recheck"}
    run_id = issue.last_verification_run_id
    if run_id is None:
        return False, ["缺少自动复测运行（last_verification_run_id 为空）"], evidence
    run = db.get(QualityRun, run_id)
    if run is None:
        return False, [f"复测运行 {run_id} 不存在"], evidence
    evidence["run_id"] = run.id
    evidence["run_code"] = run.run_code
    if run.purpose != "recheck" or run.issue_id != issue.id:
        return False, [f"运行 {run.run_code} 不是本问题的复测运行"], evidence
    if run.status != "succeeded":
        return False, [f"复测运行状态 {run.status}（需 succeeded，运行成功且数据全部通过）"], evidence
    if run.scope_key and issue.scope_key and run.scope_key != issue.scope_key:
        return False, ["复测范围与问题范围不一致（scope_key 不匹配）"], evidence
    if issue.recheck_substatus != "passed":
        return False, [f"复测子状态 {issue.recheck_substatus}（需 passed；不能以旧PASS/空结果/不同范围关闭）"], evidence
    required = (control.required_pass_count if control else 1) or 1
    if (issue.recheck_pass_streak or 0) < required:
        return False, [
            f"连续完整复测通过 {issue.recheck_pass_streak} 次，少于要求 {required} 次（FAIL/ERROR 会中断连续性）"
        ], evidence
    if issue.remediation_submitted_at and run.finished_at:
        finished = run.finished_at
        if finished.replace(tzinfo=timezone.utc) < issue.remediation_submitted_at.replace(tzinfo=timezone.utc):
            return False, ["复测执行发生在整改提交之前（旧证据不能销账）"], evidence
    if issue.remediation_submitted_at is None:
        return False, ["缺少整改提交时间（无法证明复测晚于整改）"], evidence
    # 版本一致性（T32）：清单口径已变更 → 旧 PASS 失效
    if control is not None:
        revision = db.get(QualityControlRevision, run.revision_id) if run.revision_id else None
        if revision is None or revision.version != (control.version or 1):
            return False, [
                f"复测基于版本 {revision.version if revision else '?'}，清单当前版本 {control.version or 1}；口径已变化，需按新版本复测"
            ], evidence
        evidence["control_version"] = revision.version
    # 值域版本一致性（T08）：confirmed 码集指纹已变化 → 旧 PASS 失效
    if control is not None:
        vd_det = db.scalar(
            select(QualityControlDetector).where(
                QualityControlDetector.control_id == control.id,
                QualityControlDetector.detector_kind == "value_domain",
                QualityControlDetector.status == "active",
            )
        )
        if vd_det is not None:
            from .quality_value_domain import current_fingerprint

            fp_now, fp_err = current_fingerprint(
                db, vd_det.result_mapping if isinstance(vd_det.result_mapping, dict) else {},
            )
            if fp_err is not None:
                return False, [f"值域当前不可权威判定：{fp_err}（需按新口径复测）"], evidence
            child_ids = list(db.scalars(
                select(QualityRun.id).where(QualityRun.parent_run_id == run.id)
            ).all())
            refs = [f"asset_quality_runs:{run.id}"] + [f"asset_quality_runs:{cid}" for cid in child_ids]
            # 取最新一条带值域指纹的观测（JSONB 路径过滤方言差异大，取回后在 Python 判）
            obs_list = db.scalars(
                select(QualityObservation)
                .where(QualityObservation.source_record_ref.in_(refs))
                .order_by(QualityObservation.id.desc())
                .limit(10)
            ).all()
            fp_used = next((
                (o.threshold_snapshot or {}).get("value_domain", {}).get("fingerprint")
                for o in obs_list
                if isinstance(o.threshold_snapshot, dict)
                and isinstance(o.threshold_snapshot.get("value_domain"), dict)
            ), None)
            if fp_used is None:
                return False, ["复测观测缺少值域版本指纹（无法证明口径一致），需按新版本复测"], evidence
            if fp_used != fp_now:
                return False, [
                    f"值域版本已变化（复测指纹 {fp_used[:8]}… ≠ 当前 {fp_now[:8]}…）；旧 PASS 失效，需按新值域版本复测"
                ], evidence
            evidence["value_domain_fingerprint"] = fp_now
    # 关闭瞬间复查：本范围在复测完成之后不得有更新的 FAIL（T18）
    if run.finished_at:
        newer_fail = db.scalar(
            select(QualityObservation)
            .where(
                QualityObservation.control_id == issue.control_id,
                QualityObservation.scope_key == (issue.scope_key or run.scope_key),
                QualityObservation.result_status == "fail",
                QualityObservation.observed_at > run.finished_at,
            )
            .order_by(QualityObservation.id.desc())
        )
        if newer_fail is not None:
            return False, [
                f"复测完成后存在更新的 FAIL 观测（#{newer_fail.id}），需重新复测"
            ], evidence
    evidence["checked_at"] = now.isoformat()
    return True, [], evidence


def process_inline(db: Session, *, max_runs: int = 20) -> list[dict[str, Any]]:
    """隔离/本地演示内联执行（settings.quality_execution_inline=True 时由 API 调用）。

    与 worker 同一条领取/执行/归并链路；仅用于隔离环境浏览器验收。
    """
    results: list[dict[str, Any]] = []
    for _ in range(max_runs):
        run = claim_next_run(db, f"inline:{id(db):x}")
        if run is None:
            break
        results.append(execute_claimed_run(db, run, worker_id=f"inline:{id(db):x}"))
        db.commit()
    return results

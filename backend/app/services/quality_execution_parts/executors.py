# -*- coding: utf-8 -*-
"""检测器执行器（六态结果；可注入替换用于合成验收）。

215 Day5 拆分自 quality_execution_service。
保留函数内延迟 import（call-time 解析 quality_sql_runner 符号）：
测试在 quality_sql_runner 模块对象上打 patch 仍对新调用链生效。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.quality_governance import (
    QualityControl,
    QualityControlDetector,
    QualityControlRevision,
    QualityRun,
)


@dataclass
class DetectorOutcome:
    status: str  # pass/fail/no_data/error/blocked/skipped
    metric_value: float | None = None
    numerator: float | None = None
    denominator: float | None = None
    metric_unit: str | None = None
    error_code: str | None = None
    error_message_sanitized: str | None = None
    evidence_digest: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _comparator_failed(comparator: str | None, threshold: float | None, value: float) -> bool:
    """默认口径：无阈值配置时 error_rate>0 即 FAIL；配置后按比较器。"""
    if comparator is None and threshold is None:
        return value > 0
    th = float(threshold or 0.0)
    return {
        "gt": value > th, "gte": value >= th, "lt": value < th, "lte": value <= th,
        "eq": value == th,
    }.get(comparator or "gt", value > th)


def _execute_quality_rule_sql(
    db: Session, control: QualityControl, revision: QualityControlRevision, run: QualityRun,
) -> DetectorOutcome:
    from ...models.quality import QualityRule
    from ..quality_sql_runner import execute_quality_sql

    rule = db.scalar(select(QualityRule).where(QualityRule.rule_code == run.detector_ref))
    if rule is None or not rule.enabled:
        return DetectorOutcome("blocked", error_code="RULE_UNAVAILABLE",
                               error_message_sanitized=f"规则不存在或停用: {run.detector_ref}")
    source_code = run.source_code or revision.source_code or rule.source_code or ""
    if not source_code:
        return DetectorOutcome("blocked", error_code="SOURCE_UNRESOLVED",
                               error_message_sanitized="未绑定物理数据源（source_code）")
    budget = run.budget_json if isinstance(run.budget_json, dict) else {}
    result = execute_quality_sql(
        rule_code=rule.rule_code, sql=rule.check_sql or "", source_code=source_code,
        max_rows=int(budget.get("max_rows", 1000)),
        sample_limit=int(budget.get("sample_limit", settings.quality_sample_limit)), db=db,
    )
    return _outcome_from_sql_result(control, result)


def _execute_quality_rule_metadata(
    db: Session, control: QualityControl, run: QualityRun,
) -> DetectorOutcome:
    from ...models.quality import QualityRule
    from ..quality_rule_engine import run_metadata_rule

    rule = db.scalar(select(QualityRule).where(QualityRule.rule_code == run.detector_ref))
    if rule is None or not rule.enabled:
        return DetectorOutcome("blocked", error_code="RULE_UNAVAILABLE",
                               error_message_sanitized=f"规则不存在或停用: {run.detector_ref}")
    findings = run_metadata_rule(rule, db)
    count = len(findings or [])
    return DetectorOutcome(
        "fail" if count > 0 else "pass",
        metric_value=float(count), numerator=float(count), denominator=None,
        metric_unit="finding", evidence_digest=f"findings:{count}",
    )


def _execute_probe_mapping(
    db: Session, control: QualityControl, revision: QualityControlRevision, run: QualityRun,
) -> DetectorOutcome:
    det = db.get(QualityControlDetector, run.detector_id) if run.detector_id else None
    mapping = (det.result_mapping if det is not None and isinstance(det.result_mapping, dict) else {}) or {}
    sql = mapping.get("sql")
    source_code = mapping.get("source_code") or run.source_code
    sides = mapping.get("sides")
    if isinstance(sides, list) and len(sides) >= 2:
        return _execute_cross_source(control, mapping, sides)
    if not sql or not source_code:
        return DetectorOutcome("blocked", error_code="PROBE_NOT_MAPPED",
                               error_message_sanitized="probe_template 检测器未配置平台可执行 SQL（走夜间探查执行器）")
    from ..quality_sql_runner import execute_quality_sql

    budget = run.budget_json if isinstance(run.budget_json, dict) else {}
    result = execute_quality_sql(
        rule_code=run.detector_ref or "probe", sql=sql, source_code=source_code,
        max_rows=int(budget.get("max_rows", 1000)),
        sample_limit=int(budget.get("sample_limit", settings.quality_sample_limit)), db=db,
    )
    return _outcome_from_sql_result(control, result)


def _execute_cross_source(
    control: QualityControl, mapping: dict, sides: list,
) -> DetectorOutcome:
    """双源限窗采集 → 受控区逐键比对（207 §4.5；不做跨源 JOIN）。

    mapping.sides = [{source_code, sql}, ...]；mapping.compare = {
      key_fields, compare_fields?, code_mapping?, missing_threshold_pct?, mismatch_threshold_pct?}
    """
    from ..quality_cross_source import compare_keyed_datasets, cross_source_verdict
    from ..quality_sql_runner import fetch_readonly_rows

    compare_cfg = mapping.get("compare") if isinstance(mapping.get("compare"), dict) else {}
    key_fields = compare_cfg.get("key_fields") or []
    if not key_fields:
        return DetectorOutcome("blocked", error_code="CROSS_SOURCE_CONFIG",
                               error_message_sanitized="跨源比对缺少 key_fields 配置")
    fetches: list[dict] = []
    for side in sides[:2]:
        side_code = (side or {}).get("source_code") or ""
        side_sql = (side or {}).get("sql") or ""
        if not side_code or not side_sql:
            return DetectorOutcome("blocked", error_code="CROSS_SOURCE_CONFIG",
                                   error_message_sanitized="跨源比对 side 缺少 source_code/sql")
        fetched = fetch_readonly_rows(side_sql, side_code, max_rows=1000)
        if fetched.get("status") == "source_not_found":
            return DetectorOutcome("blocked", error_code="SOURCE_NOT_REGISTERED",
                                   error_message_sanitized=fetched.get("note"))
        if fetched.get("status") == "invalid_sql":
            return DetectorOutcome("blocked", error_code="INVALID_SQL",
                                   error_message_sanitized="; ".join(fetched.get("errors", []))[:500])
        if fetched.get("status") == "failed":
            note = fetched.get("note") or ""
            code = "TIMEOUT" if "timeout" in note.lower() else "CONNECTION"
            return DetectorOutcome("error", error_code=code, error_message_sanitized=note)
        fetches.append(fetched)
    cmp = compare_keyed_datasets(
        fetches[0].get("rows", []), fetches[1].get("rows", []),
        key_fields=key_fields,
        compare_fields=compare_cfg.get("compare_fields"),
        code_mapping=compare_cfg.get("code_mapping"),
    )
    verdict = cross_source_verdict(
        cmp,
        missing_threshold_pct=float(compare_cfg.get("missing_threshold_pct", 0) or 0),
        mismatch_threshold_pct=float(compare_cfg.get("mismatch_threshold_pct", 0) or 0),
    )
    metrics = verdict.get("metrics", {})
    status = verdict["status"]
    if status == "no_data":
        return DetectorOutcome("no_data", metric_value=0.0, numerator=0, denominator=0,
                               metric_unit="%", error_code="EMPTY_SCOPE",
                               error_message_sanitized=verdict["reason"],
                               extra={"counts_equal": metrics.get("counts_equal")})
    metric = max(metrics.get("bidirectional_missing_pct", 0), metrics.get("value_mismatch_pct", 0))
    digest = hashlib.sha256(
        json.dumps(cmp.as_dict(sample_cap=3), ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()[:32]
    return DetectorOutcome(
        "fail" if verdict["status"] == "fail" else "pass",
        metric_value=metric, numerator=metrics.get("bidirectional_missing", 0),
        denominator=max(cmp.distinct_keys_a, cmp.distinct_keys_b, 1),
        metric_unit="%", evidence_digest=digest, extra={"metrics": metrics},
    )


def _execute_value_domain(
    db: Session, control: QualityControl, revision: QualityControlRevision, run: QualityRun,
) -> DetectorOutcome:
    """T08 值域通用执行器：confirmed 码集 + 物理源分布 → 权威/待结论分层。

    - pending/deprecated/conflicted/未登记 → blocked（待确认/受阻），绝不 FAIL；
    - 分布采集走 fetch_readonly_rows（受控只读）；基数超限 → blocked（口径不适配）；
    - 码集与指纹冻结进观测 threshold_snapshot.value_domain（旧运行按冻结版本留证）。
    """
    from ..quality_sql_runner import fetch_readonly_rows
    from ..quality_value_domain import (
        DEFAULT_MAX_DISTINCT, ValueDomainBindingError, build_distribution_sql,
        compare_distribution, domain_snapshot_for_observation, load_domain_verdict,
        parse_binding,
    )

    det = db.get(QualityControlDetector, run.detector_id) if run.detector_id else None
    mapping = (det.result_mapping if det is not None and isinstance(det.result_mapping, dict) else {}) or {}
    try:
        binding = parse_binding(mapping)
    except ValueDomainBindingError as exc:
        return DetectorOutcome("blocked", error_code="VD_BINDING_INVALID",
                               error_message_sanitized=str(exc))
    verdict = load_domain_verdict(db, binding)
    if not verdict.authoritative:
        code = {
            "not_registered": "VD_NOT_REGISTERED",
            "pending_only": "VD_PENDING",
            "deprecated_only": "VD_DEPRECATED",
            "conflicted_only": "VD_CONFLICTED",
            "no_enum_codes": "VD_NO_ENUM_CODES",
        }.get(verdict.status, "VD_NOT_CONFIRMED")
        snap = domain_snapshot_for_observation(binding, verdict)
        return DetectorOutcome(
            "blocked", error_code=code,
            error_message_sanitized=f"值域待确认/受阻：{verdict.message}",
            extra={"domain_snapshot": snap},
        )
    max_distinct = int(mapping.get("max_distinct") or DEFAULT_MAX_DISTINCT)
    fetched = fetch_readonly_rows(
        build_distribution_sql(binding), binding["source_code"], max_rows=max_distinct + 1,
    )
    if fetched.get("status") == "source_not_found":
        return DetectorOutcome("blocked", error_code="SOURCE_NOT_REGISTERED",
                               error_message_sanitized=fetched.get("note"))
    if fetched.get("status") == "invalid_sql":
        return DetectorOutcome("blocked", error_code="INVALID_SQL",
                               error_message_sanitized="; ".join(fetched.get("errors", []))[:500])
    if fetched.get("status") == "failed":
        note = fetched.get("note") or ""
        code = "TIMEOUT" if "timeout" in note.lower() else "CONNECTION"
        return DetectorOutcome("error", error_code=code, error_message_sanitized=note)
    rows = fetched.get("rows", [])
    if fetched.get("truncated") or len(rows) > max_distinct:
        return DetectorOutcome(
            "blocked", error_code="VD_CARDINALITY",
            error_message_sanitized=(
                f"列基数超过采样上限 {max_distinct}（分布截断，枚举口径不适用；"
                "请人工核对该列是否编码列或缩小范围）"
            ),
        )
    cmp = compare_distribution(
        rows, verdict.codes, null_is_error=bool(mapping.get("null_is_error")),
    )
    snap = domain_snapshot_for_observation(binding, verdict, cmp)
    if cmp.status == "no_data":
        return DetectorOutcome("no_data", metric_value=0.0, numerator=0, denominator=0,
                               metric_unit="%", error_code="EMPTY_SCOPE",
                               error_message_sanitized=cmp.message,
                               extra={"domain_snapshot": snap})
    rate = round(cmp.illegal / cmp.total * 100, 4) if cmp.total else 0.0
    failed = _comparator_failed(control.comparator,
                                float(control.threshold_value) if control.threshold_value is not None else None,
                                rate)
    digest = hashlib.sha256(
        json.dumps(snap, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:32]
    return DetectorOutcome(
        "fail" if failed else "pass",
        metric_value=rate, numerator=float(cmp.illegal), denominator=float(cmp.total),
        metric_unit="%", evidence_digest=digest,
        error_message_sanitized=cmp.message or None,
        extra={"domain_snapshot": snap},
    )


def _outcome_from_sql_result(control: QualityControl, result: dict[str, Any]) -> DetectorOutcome:
    status = result.get("status")
    if status == "source_not_found":
        return DetectorOutcome("blocked", error_code="SOURCE_NOT_REGISTERED",
                               error_message_sanitized=result.get("note"))
    if status == "invalid_sql":
        return DetectorOutcome("blocked", error_code="INVALID_SQL",
                               error_message_sanitized="; ".join(result.get("errors", []))[:500])
    if status == "rule_error":
        return DetectorOutcome("error", error_code="RULE_CONTRACT", error_message_sanitized=result.get("note"))
    if status == "failed":
        note = result.get("note") or ""
        code = "TIMEOUT" if "timeout" in note.lower() else "CONNECTION"
        return DetectorOutcome("error", error_code=code, error_message_sanitized=note)
    total = int(result.get("total_cnt", 0) or 0)
    error_cnt = int(result.get("error_cnt", 0) or 0)
    if total <= 0:
        return DetectorOutcome("no_data", metric_value=0.0, numerator=error_cnt, denominator=total,
                               metric_unit="%", error_code="EMPTY_SCOPE",
                               error_message_sanitized="分母为 0（零样本），按 NO_DATA 处理")
    rate = float(result.get("error_rate", 0) or 0)
    failed = _comparator_failed(control.comparator,
                                float(control.threshold_value) if control.threshold_value is not None else None,
                                rate)
    return DetectorOutcome("fail" if failed else "pass", metric_value=rate,
                           numerator=error_cnt, denominator=total, metric_unit="%")


# 测试注入点：{detector_kind: callable(db, control, revision, run) -> DetectorOutcome}
EXECUTOR_REGISTRY: dict[str, Callable[[Session, QualityControl, QualityControlRevision, QualityRun], DetectorOutcome]] = {}


def _default_executor(kind: str | None):
    if kind == "quality_rule":
        def run_sql(db, control, revision, run):
            from ...models.quality import QualityRule
            rule = db.scalar(select(QualityRule).where(QualityRule.rule_code == run.detector_ref))
            if rule is not None and (rule.execution_mode or "metadata_only") == "sql_template":
                return _execute_quality_rule_sql(db, control, revision, run)
            return _execute_quality_rule_metadata(db, control, run)
        return run_sql
    if kind == "probe_template":
        return _execute_probe_mapping
    if kind == "value_domain":
        return _execute_value_domain
    return None


def resolve_executor(kind: str | None):
    if kind and kind in EXECUTOR_REGISTRY:
        return EXECUTOR_REGISTRY[kind]
    return _default_executor(kind)

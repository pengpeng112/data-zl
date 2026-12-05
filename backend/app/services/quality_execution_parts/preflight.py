# -*- coding: utf-8 -*-
"""预检（静态/平台元数据；不访问源库）。

215 Day5 拆分自 quality_execution_service。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.quality_governance import QualityControl, QualityControlDetector
from .clock import _now
from .scope_window import (
    compute_scope_key,
    control_scope_parts,
    next_window_at,
    now_in_window,
)


@dataclass
class PreflightReport:
    executable: bool = False
    manual_required: bool = False
    blocked_reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    detectors: list[dict[str, Any]] = field(default_factory=list)
    scope_summary: dict[str, Any] = field(default_factory=dict)
    window: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "executable": self.executable,
            "manual_required": self.manual_required,
            "blocked_reasons": self.blocked_reasons,
            "warnings": self.warnings,
            "detectors": self.detectors,
            "scope_summary": self.scope_summary,
            "window": self.window,
        }


def _detector_preflight(db: Session, control: QualityControl, det: QualityControlDetector) -> dict[str, Any]:
    """单检测器可执行性（静态；不连源库）。"""
    info: dict[str, Any] = {
        "detector_id": det.id,
        "detector_kind": det.detector_kind,
        "detector_ref": det.detector_ref,
        "detector_version": det.detector_version,
        "status": det.status,
        "executable": False,
        "blocked_reason": None,
    }
    if det.status != "active":
        info["blocked_reason"] = f"检测器状态 {det.status}（需 active）"
        return info
    if det.detector_kind == "quality_rule":
        from ...models.quality import QualityRule

        rule = db.scalar(select(QualityRule).where(QualityRule.rule_code == det.detector_ref))
        if rule is None or not rule.enabled:
            info["blocked_reason"] = f"规则不存在或停用: {det.detector_ref}"
            return info
        if (rule.execution_mode or "metadata_only") == "sql_template":
            if not (rule.check_sql or "").strip():
                info["blocked_reason"] = "sql_template 规则缺少 check_sql"
                return info
            source_code = control.source_code or rule.source_code
            if not source_code:
                info["blocked_reason"] = "未绑定 source_code（清单或规则均未提供）"
                return info
            from ...models.asset_system import AssetDataSource

            src = db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == source_code))
            if src is None:
                info["blocked_reason"] = f"数据源未登记: {source_code}"
                return info
            info["executable"] = True
            info["source_code"] = source_code
            return info
        info["executable"] = True  # metadata_only 在平台库执行
        return info
    if det.detector_kind == "probe_template":
        mapping = det.result_mapping if isinstance(det.result_mapping, dict) else {}
        sides = mapping.get("sides")
        if isinstance(sides, list) and len(sides) >= 2 and all(
            (s or {}).get("source_code") and (s or {}).get("sql") for s in sides[:2]
        ):
            info["executable"] = True  # 双源限窗采集→受控区比对（不跨源 JOIN）
            info["source_code"] = sides[0].get("source_code")
            return info
        if mapping.get("sql") and (mapping.get("source_code") or control.source_code):
            info["executable"] = True
            info["source_code"] = mapping.get("source_code") or control.source_code
            return info
        info["blocked_reason"] = "probe_template 检测器未配置平台可执行 SQL（走夜间探查执行器）"
        return info
    if det.detector_kind == "value_domain":
        from ..quality_value_domain import (
            ValueDomainBindingError, load_domain_verdict, parse_binding,
        )

        mapping = det.result_mapping if isinstance(det.result_mapping, dict) else {}
        try:
            binding = parse_binding(mapping)
        except ValueDomainBindingError as exc:
            info["blocked_reason"] = str(exc)
            return info
        verdict = load_domain_verdict(db, binding)
        if not verdict.authoritative:
            info["blocked_reason"] = f"值域待确认/受阻：{verdict.message}"
            return info
        from ...models.asset_system import AssetDataSource

        src_code = binding["source_code"]
        if db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == src_code)) is None:
            info["blocked_reason"] = f"数据源未登记: {src_code}"
            return info
        info["executable"] = True
        info["source_code"] = src_code
        info["value_domain"] = {
            "code_count": len(verdict.codes),
            "fingerprint": verdict.fingerprint(),
            "effective": verdict.effective_window(),
            "pending_count": verdict.pending_count,
            "deprecated_count": verdict.deprecated_count,
        }
        if verdict.pending_count:
            info.setdefault("warnings", [])
            info["warnings"].append(
                f"另有 {verdict.pending_count} 条 pending 候选未参与权威判定（仅 confirmed {len(verdict.codes)} 条生效）"
            )
        return info
    info["blocked_reason"] = f"{det.detector_kind} 来源无平台执行器（人工/外部通道）"
    return info


def preflight_control(db: Session, control: QualityControl, *, now: datetime | None = None) -> PreflightReport:
    now = now or _now()
    report = PreflightReport()
    if control.lifecycle_status != "active":
        report.blocked_reasons.append(f"清单生命周期状态 {control.lifecycle_status}（需 active）")
    detectors = db.scalars(
        select(QualityControlDetector).where(QualityControlDetector.control_id == control.id)
    ).all()
    active = [d for d in detectors if d.status == "active"]
    auto_kinds = ("quality_rule", "probe_template", "value_domain")
    has_auto = any(d.detector_kind in auto_kinds for d in active)
    if not active or not has_auto:
        if (control.category or "") == "MANUAL" or all(
            d.detector_kind in ("manual", "external") for d in detectors
        ):
            report.manual_required = True
            reason = "手工/外部清单：无自动检测器，复测走人工验证路径"
            report.blocked_reasons.append(reason)
        else:
            report.blocked_reasons.append("无 active 自动检测器（quality_rule/probe_template/value_domain）")
    for det in active:
        info = _detector_preflight(db, control, det)
        report.detectors.append(info)
        if not info["executable"] and info["blocked_reason"]:
            report.blocked_reasons.append(
                f"检测器 {det.detector_kind}:{det.detector_ref} → {info['blocked_reason']}"
            )
    # 范围摘要
    parts = control_scope_parts(control, active[0] if active else None)
    report.scope_summary = {
        "scope_key": compute_scope_key(parts),
        "system_code": parts["system_code"] or None,
        "source_code": parts["source_code"] or None,
        "object_key": parts["object_key"] or None,
        "granularity": parts["granularity"],
    }
    # 窗口
    in_window = now_in_window(control, now)
    report.window = {
        "in_window": in_window,
        "allowed_hours": settings.quality_execution_allowed_hours or None,
        "next_window_at": None if in_window else (
            next_window_at(control, now).isoformat() if next_window_at(control, now) else None
        ),
    }
    if not in_window:
        report.warnings.append("当前不在批准执行窗口内；运行单将进入 waiting_window")
    report.executable = bool(active) and any(d["executable"] for d in report.detectors)
    return report

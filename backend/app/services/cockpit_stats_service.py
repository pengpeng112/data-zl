# -*- coding: utf-8 -*-
"""驾驶舱统计服务（215 Day5 D5-S2）。

- dashboard_assets(db)：/dashboard/summary 原 KPI 聚合（自 tables.py 机械搬运，
  旧响应字段与口径不变）。
- ai_governance_pulse(db)：AI 治理脉搏四卡 + governance_progress。统计字典定版：

  ai_sql      只计成功 ai_sql_generate 事件（AiToolCall.tool_name='ai_sql_generate'
              且 response_summary LIKE 'generated=%'；失败链路不落审计行，天然只含成功）
  ask_asset   Day3 明确事件：GovernAuditLog(module='ai', entity_type='ai_asset_ask',
              action='ask')
  tool_calls  AiToolCall 全部工具调用行（含生成审计与只读分发 tool-execute；
              不含问答子调用——ask_asset 落审计日志不落本表，无重叠加总）
  ai_quality  AiQualityJob 真实状态表聚合（GROUP BY status，不假设具体枚举）；
              附 AiQualityResult 已出结果数（1:1 job，无重叠计数）
  quality_issues  open = status 不在终止态（resolved/accepted_risk/false_positive/
              duplicate/cancelled）；resolved 按 ('resolved','accepted_risk') 口径
              （与台账已完成过滤一致）；by_status 全枚举展开

  governance_progress 复用 Day4 服务函数/同款谓词（不复制另一套统计）：
  classifications confirmed/pending_approval/rule_matched/undecided/unknown；
  value_domains confirmed/pending/conflicted（conflicted 为交叉维度，注明）；
  relations formal/candidate/pending_reviews（review 与 asset 关系表不重复加总，
  分别展示）；每个进度条分母明示，0 分母 → total=0 + 暂无数据语义（前端呈现），
  候选不计入已完成。

降级必须真实：任一子块查询异常 → 该块 available=False + error 简短状态 + 数据
null，绝不返 0 冒充"没有待办"；异常后先 db.rollback() 恢复会话再继续后续块
（只读端点无未决写事务，rollback 安全）；真实空库 = 计数 0 + available=True。
不做任何毫秒级宣称；调用方可自行计量。
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.asset import AssetColumn, AssetRelation, AssetRelationReview, AssetTable
from ..models.ai_collab import AiToolCall
from ..models.governance_base import GovernAuditLog
from ..models.quality import AiQualityJob, AiQualityResult
from ..models.quality_governance import QualityIssue
from ..models.value_domain import AssetColumnValueDomain

logger = logging.getLogger(__name__)

# 与 quality_governance_service 保持同一枚举（不另立口径）
ISSUE_TERMINAL_STATUSES = ("resolved", "accepted_risk", "false_positive", "duplicate", "cancelled")
ISSUE_RESOLVED_STATUSES = ("resolved", "accepted_risk")

_DAY7 = timedelta(days=7)


def _pulse_section(name: str, db: Session, builder) -> dict[str, Any]:
    """单节统计：异常 → available=False + null（不返 0），rollback 恢复会话。"""
    try:
        return builder(db)
    except Exception as exc:  # noqa: BLE001  # 故障隔离是本函数职责
        try:
            db.rollback()  # PG aborted transaction → 恢复会话供后续节使用
        except Exception:  # pragma: no cover
            logger.exception("cockpit pulse rollback failed")
        logger.warning("cockpit pulse section %s failed: %s", name, type(exc).__name__)
        return {"section": name, "available": False, "error": type(exc).__name__}


def dashboard_assets(db: Session) -> dict[str, Any]:
    """原 /dashboard/summary 主体聚合（自 tables.py 机械搬运，口径不变）。"""
    from ..models.asset_system import AssetDataSource, AssetSystem
    from ..models.governance import MetadataSnapshot
    from ..models.identity import IdentityDepartment, IdentityPerson, IdentitySyncDiff
    from ..models.quality import QualityCheckRun, QualityFinding, QualityRule

    tables = db.scalar(select(func.count()).select_from(AssetTable)) or 0
    columns = db.scalar(select(func.count()).select_from(AssetColumn)) or 0
    relations = db.scalar(select(func.count()).select_from(AssetRelation)) or 0
    domains = db.scalar(
        select(func.count(func.distinct(AssetTable.domain))).where(AssetTable.domain.isnot(None))
    ) or 0
    systems = db.scalar(select(func.count()).select_from(AssetSystem)) or 0
    sources_enabled = db.scalar(
        select(func.count()).select_from(AssetDataSource).where(AssetDataSource.enabled.is_(True))
    ) or 0
    sources_total = db.scalar(select(func.count()).select_from(AssetDataSource)) or 0
    persons = db.scalar(select(func.count()).select_from(IdentityPerson)) or 0
    departments = db.scalar(select(func.count()).select_from(IdentityDepartment)) or 0
    identity_diffs_open = db.scalar(
        select(func.count()).select_from(IdentitySyncDiff).where(IdentitySyncDiff.status == "open")
    ) or 0
    quality_rules = db.scalar(select(func.count()).select_from(QualityRule).where(QualityRule.enabled.is_(True))) or 0
    quality_findings_open = db.scalar(
        select(func.count())
        .select_from(QualityFinding)
        .where(QualityFinding.status.in_(["open", "acknowledged"]))
    ) or 0
    snapshots = db.scalar(select(func.count()).select_from(MetadataSnapshot)) or 0

    last_run = db.scalar(select(QualityCheckRun).order_by(QualityCheckRun.id.desc()).limit(1))
    quality_last_run = None
    if last_run:
        quality_last_run = {
            "id": last_run.id,
            "status": last_run.status,
            "total_rules": last_run.total_rules,
            "total_findings": last_run.total_findings,
            "pass_rate": last_run.pass_rate,
            "triggered_by": last_run.triggered_by,
            "finished_at": last_run.finished_at.isoformat() if last_run.finished_at else None,
        }

    domain_rows = db.execute(
        select(AssetTable.domain, func.count())
        .where(AssetTable.domain.isnot(None), AssetTable.domain != "")
        .group_by(AssetTable.domain)
        .order_by(func.count().desc())
        .limit(12)
    ).all()
    domain_top = [{"name": r[0] or "未分类", "count": int(r[1])} for r in domain_rows]
    if not domain_top and tables:
        domain_top = [{"name": "未分类", "count": tables}]

    conf_rows = db.execute(
        select(AssetRelation.confidence, func.count())
        .group_by(AssetRelation.confidence)
        .order_by(func.count().desc())
    ).all()
    relation_by_confidence = [{"name": (r[0] or "未分级"), "count": int(r[1])} for r in conf_rows]

    schema_key = func.coalesce(AssetTable.schema_name, AssetTable.namespace_name, "?")
    schema_rows = db.execute(
        select(schema_key.label("schema_key"), func.count().label("cnt"))
        .group_by(schema_key)
        .order_by(func.count().desc())
        .limit(10)
    ).all()
    schema_top = [{"name": str(r[0] or "?"), "count": int(r[1])} for r in schema_rows]

    runs = db.scalars(select(QualityCheckRun).order_by(QualityCheckRun.id.desc()).limit(7)).all()
    quality_run_trend = [
        {
            "id": r.id,
            "label": (r.finished_at or r.started_at).strftime("%m-%d")
            if (r.finished_at or r.started_at)
            else str(r.id),
            "findings": r.total_findings or 0,
            "pass_rate": r.pass_rate or 0,
        }
        for r in reversed(list(runs))
    ]

    activities: list[dict] = []
    if identity_diffs_open:
        activities.append(
            {
                "title": "人员主数据待复核",
                "desc": f"open 差异 {identity_diffs_open} 条（不自动覆盖主档）",
                "status": "待处理",
                "tone": "warning",
                "href": "/identity/sync-diffs",
            }
        )
    if quality_last_run:
        activities.append(
            {
                "title": f"最近质量检查 #{quality_last_run['id']}",
                "desc": f"findings={quality_last_run.get('total_findings') or 0}，pass_rate={quality_last_run.get('pass_rate') or 0}%",
                "status": quality_last_run.get("status") or "-",
                "tone": "primary",
                "href": "/asset/quality",
            }
        )
    if sources_enabled:
        activities.append(
            {
                "title": "数据源登记",
                "desc": f"启用 {sources_enabled}/{sources_total} 个数据源",
                "status": "运行中",
                "tone": "success",
                "href": "/asset/systems",
            }
        )
    if snapshots:
        activities.append(
            {
                "title": "元数据快照",
                "desc": f"共 {snapshots} 份 live/缓存快照",
                "status": "可对比",
                "tone": "info",
                "href": "/metadata/snapshots",
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "assets": {
            "tables": tables,
            "columns": columns,
            "relations": relations,
            "domains": domains,
        },
        "systems": systems,
        "sources_enabled": sources_enabled,
        "sources_total": sources_total,
        "persons": persons,
        "departments": departments,
        "identity_diffs_open": identity_diffs_open,
        "quality_rules": quality_rules,
        "quality_findings_open": quality_findings_open,
        "quality_last_run": quality_last_run,
        "metadata_snapshots": snapshots,
        "domain_top": domain_top,
        "relation_by_confidence": relation_by_confidence,
        "schema_top": schema_top,
        "quality_run_trend": quality_run_trend,
        "activities": activities,
    }


# ─────────────────────────────────────────────────────────────────────────
# AI 治理脉搏（新增；每节故障隔离）
# ─────────────────────────────────────────────────────────────────────────

def _ai_sql_section(db: Session) -> dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - _DAY7
    total = db.scalar(
        select(func.count()).select_from(AiToolCall)
        .where(AiToolCall.tool_name == "ai_sql_generate")
    ) or 0
    # 成功口径：生成成功才写审计行，response_summary 以 generated= 开头（含 blocked
    # 风险标记的也是成功生成——blocked 是风险扫描结果不是生成失败）。
    success = db.scalar(
        select(func.count()).select_from(AiToolCall)
        .where(AiToolCall.tool_name == "ai_sql_generate",
               AiToolCall.response_summary.like("generated=%"))
    ) or 0
    week = db.scalar(
        select(func.count()).select_from(AiToolCall)
        .where(AiToolCall.tool_name == "ai_sql_generate", AiToolCall.called_at >= cutoff)
    ) or 0
    return {
        "section": "ai_sql",
        "available": True,
        "generated_total": success,
        "audit_rows_total": total,
        "last_7d": week,
        "denominator_note": None,
    }


def _ask_asset_section(db: Session) -> dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - _DAY7
    total = db.scalar(
        select(func.count()).select_from(GovernAuditLog)
        .where(GovernAuditLog.module == "ai", GovernAuditLog.entity_type == "ai_asset_ask")
    ) or 0
    week = db.scalar(
        select(func.count()).select_from(GovernAuditLog)
        .where(GovernAuditLog.module == "ai", GovernAuditLog.entity_type == "ai_asset_ask",
               GovernAuditLog.created_at >= cutoff)
    ) or 0
    return {"section": "ask_asset", "available": True, "total": total, "last_7d": week}


def _tool_calls_section(db: Session) -> dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - _DAY7
    total = db.scalar(select(func.count()).select_from(AiToolCall)) or 0
    rows = db.execute(
        select(AiToolCall.tool_name, func.count())
        .group_by(AiToolCall.tool_name)
        .order_by(func.count().desc())
        .limit(8)
    ).all()
    week = db.scalar(
        select(func.count()).select_from(AiToolCall).where(AiToolCall.called_at >= cutoff)
    ) or 0
    return {
        "section": "tool_calls",
        "available": True,
        "total": total,
        "last_7d": week,
        "by_tool": [{"tool": r[0] or "unknown", "count": int(r[1])} for r in rows],
        "scope_note": "含 AI SQL 生成审计与只读工具分发（tool-execute）；不含问答子调用"
                      "（ask_asset 落审计日志，不落本表，无重叠加总）",
    }


def _ai_quality_section(db: Session) -> dict[str, Any]:
    jobs_total = db.scalar(select(func.count()).select_from(AiQualityJob)) or 0
    rows = db.execute(
        select(AiQualityJob.status, func.count()).group_by(AiQualityJob.status)
    ).all()
    by_status = {r[0] or "unknown": int(r[1]) for r in rows}
    results = db.scalar(select(func.count()).select_from(AiQualityResult)) or 0
    return {
        "section": "ai_quality",
        "available": True,
        "jobs_total": jobs_total,
        "by_status": by_status,
        "results_total": results,
        "scope_note": "按 asset_ai_quality_jobs 实际状态聚合（不假设枚举）；results 为"
                      "已产出 AI 结果数（与 job 1:1，不与 jobs 加总）",
    }


def _quality_issues_section(db: Session) -> dict[str, Any]:
    total = db.scalar(select(func.count()).select_from(QualityIssue)) or 0
    open_n = db.scalar(
        select(func.count()).select_from(QualityIssue)
        .where(QualityIssue.status.notin_(ISSUE_TERMINAL_STATUSES))
    ) or 0
    resolved = db.scalar(
        select(func.count()).select_from(QualityIssue)
        .where(QualityIssue.status.in_(ISSUE_RESOLVED_STATUSES))
    ) or 0
    rows = db.execute(
        select(QualityIssue.status, func.count()).group_by(QualityIssue.status)
    ).all()
    by_status = {r[0] or "unknown": int(r[1]) for r in rows}
    return {
        "section": "quality_issues",
        "available": True,
        "open": open_n,
        "resolved": resolved,
        "total": total,
        "by_status": by_status,
        "denominator_note": "分母=全部台账行；open=非终止态；resolved=resolved+accepted_risk"
                            "（其余终止态为销账类，不并入 resolved）",
    }


def _governance_progress_section(db: Session) -> dict[str, Any]:
    """复用 Day4 服务函数/同款谓词（不复制另一套统计；§10 契约）。"""
    from .governance_workbench_service import (
        classification_summary,
        relation_risk_stats,
    )

    cls = classification_summary(db)

    vd_total = db.scalar(select(func.count()).select_from(AssetColumnValueDomain)) or 0
    vd_confirmed = db.scalar(
        select(func.count()).select_from(AssetColumnValueDomain)
        .where(AssetColumnValueDomain.status == "confirmed")
    ) or 0
    vd_pending = db.scalar(
        select(func.count()).select_from(AssetColumnValueDomain)
        .where(AssetColumnValueDomain.status == "pending")
    ) or 0
    vd_deprecated = db.scalar(
        select(func.count()).select_from(AssetColumnValueDomain)
        .where(AssetColumnValueDomain.status == "deprecated")
    ) or 0
    vd_conflicted = db.scalar(
        select(func.count()).select_from(AssetColumnValueDomain)
        .where(AssetColumnValueDomain.conflict_status == "conflicted")
    ) or 0

    rel_total = db.scalar(select(func.count()).select_from(AssetRelation)) or 0
    rel_formal = db.scalar(
        select(func.count()).select_from(AssetRelation)
        .where(func.lower(func.coalesce(AssetRelation.relation_layer, "formal")) == "formal")
    ) or 0
    rel_candidate = rel_total - rel_formal
    review_total = db.scalar(select(func.count()).select_from(AssetRelationReview)) or 0
    buckets = relation_risk_stats(db)

    return {
        "section": "governance_progress",
        "available": True,
        "classifications": {
            "confirmed": cls["confirmed"],
            "pending_approval": cls["pending_approval"],
            "rule_matched": cls["rule_matched_candidates"],
            "undecided": cls["undecided_candidates"],
            "unknown": cls["unknown_candidates"],
            "current_effective_objects": cls["current_effective_objects"],
            "denominator_note": "分母=current_effective_objects（active 去重对象）；"
                                "rule_matched/undecided/unknown 为其中候选交叉维度，"
                                "candidate 未审完不算已完成",
        },
        "value_domains": {
            "confirmed": vd_confirmed,
            "pending": vd_pending,
            "deprecated": vd_deprecated,
            "conflicted": vd_conflicted,
            "total": vd_total,
            "denominator_note": "分母=值域码行总数；conflicted 为跨状态交叉维度（一行可"
                                "既 confirmed 又 conflicted），不与 confirmed/pending 加总",
        },
        "relations": {
            "formal": rel_formal,
            "candidate": rel_candidate,
            "total": rel_total,
            "pending_reviews": review_total,
            "buckets": buckets.get("buckets"),
            "denominator_note": "formal/candidate 分母=关系资产总数（relation_layer）；"
                                "pending_reviews 为复核工单数（review 表），与资产表"
                                "不重复加总；approved≠formal≠verified 不互相伪造",
        },
        "quality_issues_open": None,  # 见 quality_issues 节，不在此重复计数
    }


def ai_governance_pulse(db: Session) -> dict[str, Any]:
    """四卡 + governance_progress；逐节故障隔离，空库=0+available=True。"""
    sections = [
        _pulse_section("ai_sql", db, _ai_sql_section),
        _pulse_section("ask_asset", db, _ask_asset_section),
        _pulse_section("tool_calls", db, _tool_calls_section),
        _pulse_section("ai_quality", db, _ai_quality_section),
        _pulse_section("quality_issues", db, _quality_issues_section),
        _pulse_section("governance_progress", db, _governance_progress_section),
    ]
    available = [s for s in sections if s.get("available")]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sections": sections,
        "available_sections": len(available),
        "total_sections": len(sections),
        "degraded": len(available) < len(sections),
    }

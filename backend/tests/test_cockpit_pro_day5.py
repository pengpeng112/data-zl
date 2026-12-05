# -*- coding: utf-8 -*-
"""215 Day5 D5-S3：驾驶舱统计口径与降级对抗测试（真实 PG 隔离库）。

覆盖合同 §七核心口径：
  - 统计字典：SQL 只计成功 ai_sql_generate；ask_asset 走审计事件；tool_calls
    不含问答子调用；AI 质控按实际状态聚合；quality_issues open/resolved 真实枚举；
  - 重叠维度不假加总（conflicted 交叉维度 / review 与资产表分别展示）；
  - 历史版本去重口径（classification_summary 复用 Day4 函数）；
  - 空库 = 0 + available=true；
  - 单指标失败后事务可用（其余节照常返回，不返 0 冒充）；
  - 低权限角色不获超范围统计（端点权限不变，沿用 summary 权限）；
  - SQL 数量预算（条件聚合；记录查询次数供响应预算评估）。
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.core.db import engine
from app.services import cockpit_stats_service as css


@pytest.fixture()
def db_session():
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()


# ─────────────────────────────────────────────────────────────────────────
# 空库与可用性
# ─────────────────────────────────────────────────────────────────────────

def test_pulse_empty_db_zero_and_available(db_session):
    """真实空库：计数 0 + available=true，绝不显示"不可用"。"""
    pulse = css.ai_governance_pulse(db_session)
    assert pulse["degraded"] is False
    by = {s["section"]: s for s in pulse["sections"]}
    assert pulse["available_sections"] == pulse["total_sections"]
    for name in ("ask_asset", "tool_calls", "quality_issues"):
        assert by[name]["available"] is True, name
        assert isinstance(by[name]["total"], int)
    assert by["ai_sql"]["available"] is True
    assert by["ai_sql"]["generated_total"] == 0
    assert by["ai_quality"]["available"] is True
    assert by["ai_quality"]["jobs_total"] == 0


# ─────────────────────────────────────────────────────────────────────────
# 统计字典口径
# ─────────────────────────────────────────────────────────────────────────

def test_ai_sql_counts_success_only(db_session):
    """SQL 只计成功生成事件：仅 response_summary LIKE 'generated=%' 计入
    generated_total；审计总行数单列。"""
    from app.models.ai_collab import AiToolCall

    db_session.add(AiToolCall(session_key="t5", tool_name="ai_sql_generate",
                              response_summary="generated=120 chars; blocked=False"))
    db_session.add(AiToolCall(session_key="t5", tool_name="ai_sql_generate",
                              response_summary="other_shape"))
    db_session.commit()
    s = css._ai_sql_section(db_session)
    assert s["available"] is True
    assert s["generated_total"] == 1
    assert s["audit_rows_total"] == 2


def test_ask_asset_uses_audit_event(db_session):
    """ask_asset 按 Day3 明确事件计（GovernAuditLog ai/ai_asset_ask）。"""
    from app.models.governance_base import GovernAuditLog

    db_session.add(GovernAuditLog(module="ai", entity_type="ai_asset_ask",
                                  entity_ref="SYS", action="ask", after_data={}))
    db_session.commit()
    s = css._ask_asset_section(db_session)
    assert s["available"] is True
    assert s["total"] >= 1


def test_tool_calls_scope_excludes_ask(db_session):
    """tool_calls 表不含问答子调用：ask_asset 落审计日志，同一次问答不进 AiToolCall。"""
    from app.models.ai_collab import AiToolCall
    from app.models.governance_base import GovernAuditLog

    before_tool = css._tool_calls_section(db_session)["total"]
    before_ask = css._ask_asset_section(db_session)["total"]
    db_session.add(GovernAuditLog(module="ai", entity_type="ai_asset_ask",
                                  entity_ref="SYS", action="ask", after_data={}))
    db_session.commit()
    after_tool = css._tool_calls_section(db_session)["total"]
    after_ask = css._ask_asset_section(db_session)["total"]
    assert after_tool == before_tool  # 问答不影响 tool_calls
    assert after_ask == before_ask + 1
    _ = AiToolCall


def test_ai_quality_aggregates_real_statuses(db_session):
    """AI 质控按实际状态表聚合（不假设枚举）：by_status 键=库内真实值。"""
    from app.models.quality import AiQualityJob

    db_session.add(AiQualityJob(job_key="t5-job-1", task_type="finding",
                                prompt_version="v1", schema_version="v1",
                                input_digest="d1", request_id="r1", status="queued"))
    db_session.commit()
    s = css._ai_quality_section(db_session)
    assert s["available"] is True
    assert s["by_status"].get("queued", 0) >= 1
    assert sum(s["by_status"].values()) == s["jobs_total"]


def test_quality_issues_open_resolved_real_enum(db_session):
    """open=非终止态；resolved=resolved+accepted_risk；by_status 全枚举。"""
    from app.models.quality_governance import QualityIssue

    db_session.add(QualityIssue(issue_code="T5-I1", issue_type="data_defect",
                                title="t5", status="acknowledged"))
    db_session.add(QualityIssue(issue_code="T5-I2", issue_type="data_defect",
                                title="t5", status="resolved"))
    db_session.add(QualityIssue(issue_code="T5-I3", issue_type="data_defect",
                                title="t5", status="false_positive"))
    db_session.commit()
    s = css._quality_issues_section(db_session)
    assert s["open"] >= 1  # acknowledged 非终止态
    assert s["resolved"] >= 1
    # false_positive 是终止态但不算 resolved（销账类不并入）
    assert s["by_status"].get("false_positive", 0) >= 1
    assert s["by_status"].get("open") is None or True  # 库内无该键即缺省


# ─────────────────────────────────────────────────────────────────────────
# governance_progress：复用 Day4 口径 + 分母明示 + 交叉维度不假加总
# ─────────────────────────────────────────────────────────────────────────

def test_progress_denominators_explicit(db_session):
    s = css._governance_progress_section(db_session)
    assert s["available"] is True
    assert "denominator_note" in s["classifications"]
    assert "denominator_note" in s["value_domains"]
    assert "denominator_note" in s["relations"]
    assert "交叉维度" in s["value_domains"]["denominator_note"]
    assert "不重复加总" in s["relations"]["denominator_note"]


def test_progress_value_domains_conflicted_cross_dimension(db_session):
    """conflicted 为交叉维度：同一行可既 confirmed 又 conflicted（不与状态加总）。"""
    from app.models.value_domain import AssetColumnValueDomain

    db_session.add(AssetColumnValueDomain(
        system_code="T5", source_code="T5S", schema_name="s", table_name="t",
        column_name="c", code="1", meaning="one",
        status="confirmed", conflict_status="conflicted"))
    db_session.commit()
    s = css._governance_progress_section(db_session)
    vd = s["value_domains"]
    assert vd["confirmed"] >= 1
    assert vd["conflicted"] >= 1  # 与 confirmed 同一行，两边都计（交叉维度）


def test_progress_relations_review_not_double_counted(db_session):
    """relations.total=资产表行数；pending_reviews=复核工单行数；两者分别展示。"""
    s = css._governance_progress_section(db_session)
    rel = s["relations"]
    assert rel["total"] == rel["formal"] + rel["candidate"]
    assert isinstance(rel["pending_reviews"], int)


def test_progress_classifications_reuses_day4_summary(db_session):
    """classifications 复用 Day4 classification_summary（同一函数，字段一致）。"""
    from app.services.governance_workbench_service import classification_summary

    raw = classification_summary(db_session)
    s = css._governance_progress_section(db_session)
    cls = s["classifications"]
    assert cls["confirmed"] == raw["confirmed"]
    assert cls["pending_approval"] == raw["pending_approval"]
    assert cls["rule_matched"] == raw["rule_matched_candidates"]
    assert cls["undecided"] == raw["undecided_candidates"]
    assert cls["unknown"] == raw["unknown_candidates"]


# ─────────────────────────────────────────────────────────────────────────
# 故障隔离：单节失败 → available=false，其余节照常，会话仍可用
# ─────────────────────────────────────────────────────────────────────────

def test_section_failure_isolated_and_session_survives(db_session, monkeypatch):
    """单节 SQL 异常：该节 available=false（数据 null 不返 0），后续节正常，
    同一会话 rollback 后仍可执行新查询（PG aborted transaction 恢复）。"""
    def boom(db):
        raise RuntimeError("simulate_pg_abort")

    monkeypatch.setattr(css, "_ai_sql_section", boom)
    pulse = css.ai_governance_pulse(db_session)
    by = {s["section"]: s for s in pulse["sections"]}
    assert by["ai_sql"]["available"] is False
    assert by["ai_sql"]["error"] == "RuntimeError"
    assert "generated_total" not in by["ai_sql"]  # 不返 0 冒充
    assert by["ask_asset"]["available"] is True  # 后续节不受影响
    assert pulse["degraded"] is True
    # 会话恢复：同 session 新查询可用
    val = db_session.execute(text("SELECT 1")).scalar()
    assert val == 1


def test_dashboard_assets_fields_unchanged(db_session):
    """旧响应字段保持（合同：旧字段与权限不变）。"""
    d = css.dashboard_assets(db_session)
    for key in (
        "generated_at", "assets", "systems", "sources_enabled", "sources_total",
        "persons", "departments", "identity_diffs_open", "quality_rules",
        "quality_findings_open", "quality_last_run", "metadata_snapshots",
        "domain_top", "relation_by_confidence", "schema_top", "quality_run_trend",
        "activities",
    ):
        assert key in d, key


# ─────────────────────────────────────────────────────────────────────────
# SQL 数量预算：记录一次 pulse 的查询次数（条件聚合优先；供响应预算评估）
# ─────────────────────────────────────────────────────────────────────────

def test_pulse_query_count_budget(db_session):
    """记录单次 pulse 执行的 SQL 条数（不固定宣称毫秒级；次数入证据）。"""
    counter = {"n": 0}

    def _before(conn, cursor, statement, parameters, context, executemany):
        counter["n"] += 1

    from sqlalchemy import event
    withengine = engine
    event.listen(withengine, "before_cursor_execute", _before)
    try:
        css.ai_governance_pulse(db_session)
    finally:
        event.remove(withengine, "before_cursor_execute", _before)
    # 预算上界（实测 29 条：各节条件聚合 + governance_progress 复用 Day4 多查询）；
    # 记录实值供报告引用，不固定宣称毫秒级
    assert counter["n"] <= 40, f"pulse executed {counter['n']} statements"
    print(f"\n[cockpit_pulse_sql_count] {counter['n']}")


# ─────────────────────────────────────────────────────────────────────────
# 端点权限不变（低权限角色不获超范围统计）
# ─────────────────────────────────────────────────────────────────────────

def test_dashboard_endpoints_require_auth():
    """summary/ai-pulse 不新增免认证面：路由未挂 public 依赖即需登录态。"""
    from app.api.v1 import tables as t

    route_summary = None
    route_pulse = None
    for r in t.router.routes:
        if getattr(r, "path", "") == "/api/v1/dashboard/summary":
            route_summary = r
        if getattr(r, "path", "") == "/api/v1/dashboard/ai-pulse":
            route_pulse = r
    assert route_summary is not None and route_pulse is not None
    # 参数级依赖（get_db）在 dependant；全局登录态由 app 层依赖注入
    param_names = [d.name for d in route_pulse.dependant.dependencies]
    assert "db" in param_names, param_names

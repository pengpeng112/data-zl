# -*- coding: utf-8 -*-
"""PKG-POLISH-2：AI 写 SQL 全天候确定性规则引擎 + 关联标准资产匹配。

验收要点：
- allow_rule_fallback 默认 False：院内模型不可用仍 503（Day2 契约不变）；
- True 时本地规则引擎按正式 JOIN/方言限量规范生成模板，四方言均过
  sqlglot 解析与 scan_sql_risk_pro 且 blocked=False，engine_mode 如实标注；
- 审计落 engine_mode=rule_fallback；无表 422；
- related_recipes 匹配关系配方与认证查询资产，SQL 全文守 ai.sql.full_read。
"""
from __future__ import annotations

import pytest

from app.models.asset import AssetColumn, AssetRelation, AssetTable
from app.models.asset_system import AssetDataSource, AssetSystem
from app.models.query_asset import AssetQueryDefinition, AssetQueryVersion
from app.models.recipe import AssetRelationRecipe
from app.models.value_domain import AssetColumnValueDomain
from app.services import hospital_llm_client
from app.services.ai_sql_enhancer import (
    build_deterministic_readonly_sql,
    scan_sql_risk_pro,
)
from app.services.hospital_llm_client import HospitalLlmError, HospitalLlmResponse
from app.services.sql_ast import parse_sql


# ---------------------------------------------------------------- seed

def _add_table(db, system, src, schema, table, columns, cn="", pk=None):
    first_col = next(iter(columns)) if columns else None
    db.add(AssetTable(system_code=system, source_code=src, schema_name=schema,
                      table_name=table, table_name_cn=cn, pk=pk or first_col))
    db.add_all([AssetColumn(system_code=system, source_code=src, schema_name=schema,
                            table_name=table, column_name=c, column_name_cn=cnm)
                for c, cnm in columns.items()])


@pytest.fixture()
def p2_systems(db_session):
    """四方言各一系统（DC=oracle 带关系与值域；PGX=postgres；MYX=mysql；MSX=mssql）。"""
    s = db_session
    for code, name, src, dbtype in [
        ("DC", "数据中心", "ods_a", "oracle"),
        ("PGX", "PG系统", "pg_a", "postgresql"),
        ("MYX", "MySQL系统", "my_a", "mysql"),
        ("MSX", "MSSQL系统", "ms_a", "sqlserver"),
    ]:
        s.add(AssetSystem(system_code=code, system_name_cn=name, status="active"))
        s.add(AssetDataSource(system_code=code, source_code=src, source_name_cn=src, db_type=dbtype))
    visits_cols = {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                   "DISCHARGE_DISPOSITION": "离院方式", "DISCHARGE_DATE_TIME": "出院时间"}
    _add_table(s, "DC", "ods_a", "R1", "VISITS", visits_cols, cn="病案首页", pk="PATIENT_ID,VISIT_ID")
    _add_table(s, "DC", "ods_a", "R1", "EXAM_MASTER",
               {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数", "EXAM_NO": "检查号"}, cn="检查主记录")
    s.add(AssetRelation(
        from_system_code="DC", to_system_code="DC",
        from_source_code="ods_a", to_source_code="ods_a",
        from_schema_name="R1", from_table_name="VISITS", from_columns="PATIENT_ID+VISIT_ID",
        to_schema_name="R1", to_table_name="EXAM_MASTER", to_columns="PATIENT_ID+VISIT_ID",
        join_condition="VISITS.PATIENT_ID = EXAM_MASTER.PATIENT_ID AND VISITS.VISIT_ID = EXAM_MASTER.VISIT_ID",
        relation_layer="formal", validation_status="validated", cardinality="1:N",
    ))
    for code, src in [("PGX", "pg_a"), ("MYX", "my_a"), ("MSX", "ms_a")]:
        _add_table(s, code, src, "P1", "VISITS", visits_cols, cn="就诊", pk="PATIENT_ID,VISIT_ID")
    for code_, meaning in [("4", "非医嘱离院"), ("5", "死亡")]:
        s.add(AssetColumnValueDomain(
            system_code="DC", source_code="ods_a", schema_name="R1", table_name="VISITS",
            column_name="DISCHARGE_DISPOSITION", code=code_, meaning=meaning,
            domain_kind="enum", status="confirmed", conflict_status="none"))
    # 可复用标准资产：关系配方 + 认证查询（含现行 active 版本）
    s.add(AssetRelationRecipe(
        recipe_id="RC_P2_VISIT_EXAM", version=1, recipe_name="就诊检查关联视图",
        description="住院就诊与检查主记录标准关联口径", status="active", is_active=True,
        ai_readable=True, source_system="DC", primary_tables=["R1.VISITS", "R1.EXAM_MASTER"],
        joins=[{"from": "R1.VISITS", "to": "R1.EXAM_MASTER"}],
        generated_sql="SELECT v.PATIENT_ID FROM R1.VISITS v", sql_dialect="oracle",
        content_hash="p2rc0001"))
    s.add(AssetQueryDefinition(
        query_code="QRY_P2_01", title="住院离院方式月度统计", purpose="按月统计离院方式分布",
        system_code="DC", source_code="ods_a", ai_readable=True, status="active"))
    s.add(AssetQueryVersion(
        query_code="QRY_P2_01", query_id=1, version=1, status="active", is_active=True,
        dialect="oracle", sql_text="SELECT 1 FROM R1.VISITS WHERE ROWNUM <= 10",
        sql_sha256="a" * 64, certification_status="certified"))
    s.commit()
    return s


def _llm_not_configured(self, prompt, max_tokens=None):
    raise HospitalLlmError(error_class="not_configured", message="key missing")


def _llm_ok(sql_text, cls=HospitalLlmResponse):
    def _complete(self, prompt, max_tokens=None):
        return cls(text=sql_text, model="mock", raw={})
    return _complete


# ---------------------------------------------------------------- P2-01..03 契约：默认 503 与开关降级

def test_p2_01_default_keeps_503_day2_contract(client, p2_systems, monkeypatch):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按离院方式统计出院患者", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"]})
    assert resp.status_code == 503, resp.text
    assert "院内模型暂不可用" in resp.json()["detail"]


def test_p2_02_explicit_false_still_503(client, p2_systems, monkeypatch):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按离院方式统计出院患者", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"],
        "allow_rule_fallback": False})
    assert resp.status_code == 503, resp.text


def test_p2_03_fallback_on_returns_200_rule_mode(client, p2_systems, monkeypatch):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按离院方式统计出院患者", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"],
        "allow_rule_fallback": True})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["engine_mode"] == "deterministic_rule_fallback"
    assert data["degrade_note"] and "本地元数据规则引擎" in data["degrade_note"]
    assert data["executed"] is False
    assert data["sql"].lstrip().upper().startswith("--") is False or "SELECT" in data["sql"].upper()
    assert not data["risk"].get("blocked")


# ---------------------------------------------------------------- P2-04..07 四方言模板均过双门禁

@pytest.mark.parametrize("system,source,dialect,limit_sig", [
    ("DC", "ods_a", "oracle", "ROWNUM <= 100"),
    ("PGX", "pg_a", "postgres", "LIMIT 100"),
    ("MYX", "my_a", "mysql", "LIMIT 100"),
    ("MSX", "ms_a", "mssql", "TOP (100)"),
])
def test_p2_04_four_dialects_pass_sqlglot_and_risk_pro(
    client, p2_systems, monkeypatch, system, source, dialect, limit_sig):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "查一下就诊患者的明细", "system_code": system,
        "source_code": source, "selected_tables": ["VISITS"],
        "allow_rule_fallback": True})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["dialect"] == dialect
    sql = data["sql"]
    assert limit_sig in sql, f"{dialect} 模板缺限量语法：{sql}"
    parse_sql(sql, dialect=dialect)  # sqlglot 解析不抛
    pro = scan_sql_risk_pro(sql, dialect=dialect, system_code=system, source_code=source)
    assert pro["blocked"] is False, pro


def test_p2_05_oracle_template_join_and_projection_use_real_metadata(client, p2_systems, monkeypatch):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按离院方式统计出院患者并关联检查", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS", "R1.EXAM_MASTER"],
        "allow_rule_fallback": True})
    assert resp.status_code == 200, resp.text
    sql = resp.json()["data"]["sql"].upper()
    # 上下文表按 sorted 排序取首表为主表（EXAM_MASTER < VISITS），JOIN 方向无关；
    # 组合键完整性：JOIN ON 同时绑定 PATIENT_ID 与 VISIT_ID
    assert "LEFT JOIN R1.VISITS T1" in sql or "LEFT JOIN R1.EXAM_MASTER T1" in sql
    assert "T0.PATIENT_ID = T1.PATIENT_ID" in sql and "T0.VISIT_ID = T1.VISIT_ID" in sql
    # 投影列均来自真实元数据（PATIENT_ID 主键优先）
    assert "T0.PATIENT_ID" in sql


# ---------------------------------------------------------------- P2-06..08 值域提示 / 无表 422 / 大表绑定

def test_p2_06_confirmed_domain_hint_comment(client, p2_systems, monkeypatch):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按离院方式统计出院患者", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"],
        "allow_rule_fallback": True})
    data = resp.json()["data"]
    assert any("DISCHARGE_DISPOSITION IN ('4', '5')" in h for h in data["rule_engine"]["domain_hints"]), data["sql"]
    assert "可选已确认值域过滤" in data["sql"]


def test_p2_07_no_table_match_422_even_with_fallback(client, p2_systems, monkeypatch):
    # DC 的 VISITS 带 confirmed 值域加成，任意问题也会被推荐；换无值域的 PGX 验证 422
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "zzzqqqxxx 无关词", "system_code": "PGX",
        "source_code": "pg_a", "selected_tables": [],
        "allow_rule_fallback": True})
    assert resp.status_code == 422, resp.text


def test_p2_08_big_table_main_pg_gets_structural_bound(db_session):
    _add_table(db_session, "PGX", "pg_a", "HIS", "LAB_RESULT",
               {"TEST_NO": "标本号", "PATIENT_ID": "患者", "RESULT": "结果"}, cn="检验结果")
    db_session.commit()
    ctx = {
        "dialect": "postgres",
        "tables": [{"schema_name": "HIS", "table_name": "LAB_RESULT", "pk": "TEST_NO",
                    "columns": ["TEST_NO", "PATIENT_ID", "RESULT"], "column_labels": {}}],
        "relations": [], "value_domains": [],
    }
    rule = build_deterministic_readonly_sql("检验结果明细", "postgres", ctx)
    assert any("TEST_NO = 'TODO" in p for p in rule["big_table_bounds"])
    pro = scan_sql_risk_pro(rule["sql"], dialect="postgres")
    assert pro["blocked"] is False, pro


# ---------------------------------------------------------------- P2-09..10 engine_mode 诚实标注与审计

def test_p2_09_llm_success_marks_hospital_llm(client, p2_systems, monkeypatch):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete",
                        _llm_ok("SELECT v.PATIENT_ID FROM R1.VISITS v WHERE ROWNUM <= 100;"))
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按离院方式统计出院患者", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"]})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["engine_mode"] == "hospital_llm"
    assert data.get("degrade_note") is None


def test_p2_10_audit_records_engine_mode_rule_fallback(client, p2_systems, monkeypatch):
    from app.models.ai_collab import AiToolCall

    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按离院方式统计出院患者", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"],
        "allow_rule_fallback": True})
    assert resp.status_code == 200, resp.text
    row = p2_systems.query(AiToolCall).filter(
        AiToolCall.tool_name == "ai_sql_generate",
        AiToolCall.request["engine_mode"].as_string() == "deterministic_rule_fallback",
    ).order_by(AiToolCall.id.desc()).first()
    assert row is not None, "审计必须落 engine_mode=deterministic_rule_fallback"
    assert "rule_fallback" in (row.response_summary or "")


# ---------------------------------------------------------------- P2-11..13 关联标准资产匹配

def test_p2_11_generate_response_carries_related_recipes(client, p2_systems, monkeypatch):
    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", _llm_not_configured)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "按月统计住院离院方式分布", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"],
        "allow_rule_fallback": True})
    data = resp.json()["data"]
    related = data["related_recipes"]
    queries = [q["query_code"] for q in related["query_assets"]]
    recipes = [r["id"] for r in related["relation_recipes"]]
    assert "QRY_P2_01" in queries, queries
    assert "RC_P2_VISIT_EXAM" in recipes, recipes
    # 平台管理员通配权限：SQL 全文可见并标注 granted
    q = next(x for x in related["query_assets"] if x["query_code"] == "QRY_P2_01")
    assert q["sql_available"] == "granted" and q["sql_text"]


def test_p2_12_related_recipes_helper_strips_sql_without_request(p2_systems):
    from app.api.v1.ai import _match_related_recipes

    matched = _match_related_recipes(p2_systems, system_code="DC",
                                     question="按月统计住院离院方式分布",
                                     selected_tables=["R1.VISITS"])
    q = next(x for x in matched["query_assets"] if x["query_code"] == "QRY_P2_01")
    assert "sql_text" not in q, "无请求上下文（无 ai.sql.full_read）不得带 SQL 全文"
    assert q["sql_available"] == "full_read_permission_required"
    assert q["sql_sha256"]
    r = next(x for x in matched["relation_recipes"] if x["id"] == "RC_P2_VISIT_EXAM")
    assert "generated_sql" not in r
    assert r["link"] == "/asset/relation-recipes"


def test_p2_13_related_recipes_get_endpoint(client, p2_systems):
    resp = client.get("/api/v1/ai/ai-sql/related-recipes", params={
        "system_code": "DC", "question": "离院方式分布", "tables": ["R1.VISITS"]})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["relation_recipes"] or data["query_assets"]
    assert data["sql_full_read"] is True  # 测试客户端为平台管理员


# ---------------------------------------------------------------- P2-14..16 单元：确定性/组合键/空上下文

def test_p2_14_rule_engine_deterministic_repeat():
    ctx = {
        "dialect": "oracle",
        "tables": [
            {"schema_name": "R1", "table_name": "A", "pk": "ID",
             "columns": ["ID", "NAME", "STATUS"], "column_labels": {"NAME": "名称"}},
            {"schema_name": "R1", "table_name": "B", "pk": "ID",
             "columns": ["ID", "A_ID", "AMT"], "column_labels": {}},
        ],
        "relations": [
            {"id": 1, "from_table": "R1.A", "to_table": "R1.B",
             "from_columns": ["ID"], "to_columns": ["A_ID"],
             "join_condition": "x", "cardinality": "1:N"},
        ],
        "value_domains": [],
    }
    r1 = build_deterministic_readonly_sql("名称 明细", "oracle", ctx)
    r2 = build_deterministic_readonly_sql("名称 明细", "oracle", ctx)
    assert r1["sql"] == r2["sql"], "同输入必须生成完全一致的模板"
    assert scan_sql_risk_pro(r1["sql"], dialect="oracle")["blocked"] is False


def test_p2_15_rule_engine_no_tables_raises():
    with pytest.raises(ValueError):
        build_deterministic_readonly_sql("任意问题", "oracle", {"tables": [], "relations": []})


def test_p2_16_rule_engine_comment_no_semicolon_multistatement_false_positive():
    ctx = {
        "dialect": "oracle",
        "tables": [{"schema_name": "R1", "table_name": "V", "pk": "ID",
                    "columns": ["ID", "FLAG"], "column_labels": {"FLAG": "标志"}}],
        "relations": [],
        "value_domains": [
            {"schema_name": "R1", "table_name": "V", "column_name": "FLAG",
             "domain_kind": "enum", "code": "1", "meaning": "是"},
            {"schema_name": "R1", "table_name": "V", "column_name": "FLAG",
             "domain_kind": "enum", "code": "0", "meaning": "否"},
        ],
    }
    rule = build_deterministic_readonly_sql("按标志筛选", "oracle", ctx)
    pro = scan_sql_risk_pro(rule["sql"], dialect="oracle")
    assert not pro["risk_flags"].get("multi_statement"), pro
    assert pro["blocked"] is False

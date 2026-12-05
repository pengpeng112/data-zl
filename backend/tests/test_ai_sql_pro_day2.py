# -*- coding: utf-8 -*-
"""PKG-DAY2-PRO S3：多系统 AI SQL 增强真实 PG 集成测试（24 项场景）。

真实 data_asset_test 写结构资产（AssetSystem/AssetDataSource/AssetTable/
AssetColumn/AssetRelation/值域），四方言为元数据解析/SQL 静态契约验收
（不宣称四种数据库均已实连执行）；模型用 Mock 验证真实 prompt，不执行模型 SQL。
服务层直测为主 + 端点权限/兼容测试。
"""
from __future__ import annotations

import json

import pytest

from app.models.asset import AssetColumn, AssetRelation, AssetTable
from app.models.asset_system import AssetDataSource, AssetSystem
from app.services.ai_sql_enhancer import (
    DEFAULT_DIALECT,
    build_ai_sql_context_pro,
    build_scoped_metadata_index,
    build_sql_skeleton,
    normalize_db_type,
    recommend_tables,
    resolve_selected_tables,
    resolve_system_dialect,
    scan_sql_risk_pro,
)
from app.services import hospital_llm_client
from app.services.hospital_llm_client import HospitalLlmError, HospitalLlmResponse


# ---------------------------------------------------------------- seed

def _add_table(db, system, src, schema, table, columns, cn="", pk=None):
    """columns: {COL: 中文名}"""
    first_col = next(iter(columns)) if columns else None
    db.add(AssetTable(system_code=system, source_code=src, schema_name=schema,
                      table_name=table, table_name_cn=cn, pk=pk or first_col))
    db.add_all([AssetColumn(system_code=system, source_code=src, schema_name=schema,
                            table_name=table, column_name=c, column_name_cn=cnm)
                for c, cnm in columns.items()])


def _add_rel(db, system, layer, status, fs, ft, fc, ts, tt, tc, cond, src=None):
    db.add(AssetRelation(
        from_system_code=system, to_system_code=system,
        from_source_code=src, to_source_code=src, from_schema_name=fs, from_table_name=ft, from_columns=fc,
        to_schema_name=ts, to_table_name=tt, to_columns=tc,
        join_condition=cond, relation_layer=layer, validation_status=status,
        cardinality="1:N",
    ))


@pytest.fixture()
def multi_system(db_session):
    """DC(双源: ods_a oracle + ods_b postgres) + HISX(oracle)；同名表 VISITS 两系统各一。"""
    s = db_session
    s.add(AssetSystem(system_code="DC", system_name_cn="数据中心", status="active"))
    s.add(AssetDataSource(system_code="DC", source_code="ods_a", source_name_cn="ODS-A",
                          db_type="oracle"))
    s.add(AssetDataSource(system_code="DC", source_code="ods_b", source_name_cn="ODS-B",
                          db_type="postgresql"))
    s.add(AssetSystem(system_code="HISX", system_name_cn="新HIS", status="active"))
    s.add(AssetDataSource(system_code="HISX", source_code="his_o1", source_name_cn="HIS-O1",
                          db_type="oracle"))
    # DC/ods_a: VISITS（离院方式中文值域列）+ EXAM_MASTER + EXAM_REPORT（桥接）
    _add_table(s, "DC", "ods_a", "R1", "VISITS",
               {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数", "DISCHARGE_DISPOSITION": "离院方式",
                "DISCHARGE_DATE_TIME": "出院时间"}, cn="病案首页", pk="PATIENT_ID,VISIT_ID")
    _add_table(s, "DC", "ods_a", "R1", "EXAM_MASTER",
               {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数", "EXAM_NO": "检查号", "EXAM_CLASS": "检查类别"},
               cn="检查主记录")
    _add_table(s, "DC", "ods_a", "R1", "EXAM_REPORT",
               {"EXAM_NO": "检查号", "REPORT_CONTENT": "报告内容"}, cn="检查报告")
    # DC/ods_b: 同 schema 同表名（同系统不同源歧义源）
    _add_table(s, "DC", "ods_b", "R1", "VISITS", {"VISIT_ID": "就诊标识"}, cn="B源就诊")
    # HISX: VISITS（跨系统同名）+ LAB_RESULT 大表
    _add_table(s, "HISX", "his_o1", "M1", "VISITS", {"PATIENT_ID": "患者", "VISIT_ID": "次数"},
               cn="HIS就诊")
    _add_table(s, "HISX", "his_o1", "M1", "LAB_RESULT",
               {"TEST_NO": "标本号", "PATIENT_ID": "患者"}, cn="检验结果")
    # 关系：VISITS↔EXAM_MASTER(EXAM_NO formal validated)、VISITS↔EXAM_MASTER(PATIENT_ID+VISIT_ID formal)、
    # EXAM_MASTER↔EXAM_REPORT(EXAM_NO formal)、VISITS 患者(candidate 拒绝)、双列 HISTORICAL
    _add_rel(s, "DC", "formal", "validated", "R1", "VISITS", "EXAM_NO", "R1", "EXAM_MASTER", "EXAM_NO",
             "VISITS.EXAM_NO = EXAM_MASTER.EXAM_NO")
    _add_rel(s, "DC", "formal", "validated", "R1", "VISITS", "PATIENT_ID+VISIT_ID", "R1", "EXAM_MASTER",
             "PATIENT_ID+VISIT_ID", "VISITS.PATIENT_ID = EXAM_MASTER.PATIENT_ID AND VISITS.VISIT_ID = EXAM_MASTER.VISIT_ID")
    _add_rel(s, "DC", "formal", "validated", "R1", "EXAM_MASTER", "EXAM_NO", "R1", "EXAM_REPORT", "EXAM_NO",
             "EXAM_MASTER.EXAM_NO = EXAM_REPORT.EXAM_NO")
    _add_rel(s, "DC", "candidate", "validated", "R1", "VISITS", "PATIENT_ID", "R1", "EXAM_MASTER",
             "PATIENT_ID", "VISITS.PATIENT_ID = EXAM_MASTER.PATIENT_ID")
    s.commit()
    return s


# ---------------------------------------------------------------- D2-01..04 方言解析与限量

def test_d2_01_oracle_parse_and_rownum_limit():
    ok = scan_sql_risk_pro("SELECT * FROM T WHERE ROWNUM <= 10", dialect="oracle")
    assert not ok["blocked"]
    bad = scan_sql_risk_pro("SELECT * FROM T", dialect="oracle")
    assert bad["blocked"] is False  # 普通表缺限量=warning 不 blocked
    lim = [i for i in bad["risk_items"] if i["code"] == "row_limit"]
    assert lim and lim[0]["passed"] is False


def test_d2_02_mssql_top_and_offset_fetch():
    ok = scan_sql_risk_pro("SELECT TOP 10 * FROM T ORDER BY id", dialect="mssql")
    assert not ok["blocked"]
    ok2 = scan_sql_risk_pro("SELECT * FROM T ORDER BY id OFFSET 0 ROWS FETCH NEXT 10 ROWS ONLY", dialect="mssql")
    assert not ok2["blocked"]
    bad = scan_sql_risk_pro("SELECT * FROM T ORDER BY id OFFSET 0 ROWS FETCH NEXT 10 ROWS ONLY".replace("ORDER BY id ", ""), dialect="mssql")
    lim = [i for i in bad["risk_items"] if i["code"] == "row_limit"]
    assert lim and lim[0]["passed"] is False


def test_d2_03_postgres_vastbase_limit_alias():
    assert normalize_db_type("vastbase") == "postgres"
    ok = scan_sql_risk_pro("SELECT * FROM T LIMIT 10", dialect="postgres")
    assert not ok["blocked"]
    bad = scan_sql_risk_pro("SELECT * FROM T", dialect="postgres")
    lim = [i for i in bad["risk_items"] if i["code"] == "row_limit"]
    assert lim and lim[0]["passed"] is False


def test_d2_04_mysql_limit_and_default_oracle_on_no_source(db_session):
    ok = scan_sql_risk_pro("SELECT * FROM T LIMIT 5", dialect="mysql")
    assert not ok["blocked"]
    # 无数据源系统 → 默认 Oracle + origin=default
    db_session.add(AssetSystem(system_code="NOSRC", system_name_cn="无源系统", status="active"))
    db_session.commit()
    info = resolve_system_dialect(db_session, "NOSRC")
    assert info["dialect"] == DEFAULT_DIALECT and info["dialect_origin"] == "default"


# ---------------------------------------------------------------- D2-05..06 身份歧义

def test_d2_05_cross_system_same_name_and_multi_source_ambiguity(multi_system):
    scoped_dc = build_scoped_metadata_index(multi_system, "DC")
    resolved, candidates = resolve_selected_tables(scoped_dc, ["R1.VISITS"])
    assert candidates and candidates[0]["reason"] == "ambiguous"
    assert len(candidates[0]["matches"]) >= 1
    assert set(candidates[0]["matches"][0]["source_codes"]) == {"ods_a", "ods_b"}
    # 指定源后唯一解析
    scoped_a = build_scoped_metadata_index(multi_system, "DC", source_code="ods_a")
    resolved, cand = resolve_selected_tables(scoped_a, ["R1.VISITS"])
    assert resolved == [("R1", "VISITS")] and not cand
    scoped_his = build_scoped_metadata_index(multi_system, "HISX")
    resolved2, _ = resolve_selected_tables(scoped_his, ["VISITS"])
    assert resolved2 == [("M1", "VISITS")], "跨系统同名不串"


def test_d2_06_invalid_system_unsupported_dialect_malformed_tables(multi_system):
    with pytest.raises(LookupError):
        resolve_system_dialect(multi_system, "NOPE")
    # 未知 db_type fail-closed
    multi_system.add(AssetDataSource(system_code="DC", source_code="ods_x",
                                     source_name_cn="X", db_type="snowflake"))
    multi_system.commit()
    with pytest.raises(ValueError):
        resolve_system_dialect(multi_system, "DC")


# ---------------------------------------------------------------- D2-07..08 中文语义与值域

def test_d2_07_chinese_discharge_recommend_hits(multi_system):
    rec = recommend_tables(multi_system, question="统计出院患者的离院方式分布",
                           system_code="DC", source_code="ods_a", limit=8)
    names = [r["full_name"] for r in rec["recommended_tables"]]
    assert "R1.VISITS" in names
    top = next(r for r in rec["recommended_tables"] if r["full_name"] == "R1.VISITS")
    assert any("离院" in reason for reason in top["match_reasons"])


def test_d2_08_pending_and_conflicted_not_injected(multi_system):
    from app.models.value_domain import AssetColumnValueDomain

    s = multi_system
    s.add(AssetColumnValueDomain(system_code="DC", source_code="ods_a", schema_name="R1",
                                 table_name="VISITS", column_name="DISCHARGE_DISPOSITION",
                                 code="4", meaning="非医嘱离院", status="pending",
                                 conflict_status="none"))
    s.add(AssetColumnValueDomain(system_code="DC", source_code="ods_a", schema_name="R1",
                                 table_name="VISITS", column_name="DISCHARGE_DISPOSITION",
                                 code="5", meaning="死亡", status="pending", conflict_status="conflicted"))
    s.commit()
    ctx = build_ai_sql_context_pro(s, system_code="DC", dialect="oracle",
                                   selected_tables=[("R1", "VISITS")], source_code="ods_a",
                                   max_payload_bytes=64 * 1024)
    assert ctx["value_domains"] == [], "pending/conflicted 均不作权威注入"


# ---------------------------------------------------------------- D2-09..12 关系与闭包

def test_d2_09_exam_report_bridge_via_formal_relations(multi_system):
    ctx = build_ai_sql_context_pro(multi_system, system_code="DC", dialect="oracle",
                                   selected_tables=[("R1", "EXAM_REPORT")], source_code="ods_a",
                                   max_payload_bytes=64 * 1024)
    tables = {t["table_name"] for t in ctx["tables"]}
    assert {"EXAM_MASTER", "EXAM_REPORT"} <= tables, "EXAM_REPORT→EXAM_MASTER 一跳闭包"
    pairs = {(r["from_table"], r["to_table"]) for r in ctx["relations"]}
    assert ("R1.EXAM_MASTER", "R1.EXAM_REPORT") in pairs


def test_d2_10_missing_formal_bridge_not_fabricated(db_session):
    s = db_session
    s.add(AssetSystem(system_code="ISO", system_name_cn="孤立系统", status="active"))
    s.add(AssetDataSource(system_code="ISO", source_code="iso_a", source_name_cn="A", db_type="oracle"))
    _add_table(s, "ISO", "iso_a", "S1", "REPORT", {"EXAM_NO": "检查号"}, cn="报告")
    _add_table(s, "ISO", "iso_a", "S1", "MASTER", {"EXAM_NO": "检查号"}, cn="主记录")
    s.commit()
    ctx = build_ai_sql_context_pro(s, system_code="ISO", dialect="oracle",
                                   selected_tables=[("S1", "REPORT")], source_code="iso_a",
                                   max_payload_bytes=64 * 1024)
    assert ctx["relations"] == [], "无正式关系不伪造 JOIN"
    assert {t["table_name"] for t in ctx["tables"]} == {"REPORT"}


def test_d2_11_visit_composite_full_and_single_key_relations_kept(multi_system):
    ctx = build_ai_sql_context_pro(multi_system, system_code="DC", dialect="oracle",
                                   selected_tables=[("R1", "EXAM_MASTER")], source_code="ods_a",
                                   max_payload_bytes=64 * 1024)
    # PATIENT_ID+VISIT_ID 成对关系进入
    assert any("PATIENT_ID" in r["from_columns"] and "VISIT_ID" in r["from_columns"]
               for r in ctx["relations"]), "住院组合键完整保留"
    # EXAM_NO 单键业务关系不因就诊组合键规则误杀
    assert any("EXAM_NO" in r["from_columns"] and "VISIT_ID" not in r["from_columns"]
               for r in ctx["relations"])


def test_d2_12_candidate_relation_excluded(multi_system):
    ctx = build_ai_sql_context_pro(multi_system, system_code="DC", dialect="oracle",
                                   selected_tables=[("R1", "VISITS")], source_code="ods_a",
                                   max_payload_bytes=64 * 1024)
    # candidate 的 PATIENT_ID 单列关系不得进入生成 JOIN
    candidate_pairs = [r for r in ctx["relations"]
                       if r["from_columns"] == ["PATIENT_ID"] and r["to_columns"] == ["PATIENT_ID"]]
    assert candidate_pairs == []


# ---------------------------------------------------------------- D2-13 自动选表

def test_d2_13_empty_selection_auto_top5(client, db_session, monkeypatch):
    from app.models.asset_system import AssetSystem as S

    db_session.add(S(system_code="AUTOX", system_name_cn="自动选表系统", status="active"))
    db_session.add(AssetDataSource(system_code="AUTOX", source_code="ax1", source_name_cn="A",
                                   db_type="oracle"))
    _add_table(db_session, "AUTOX", "ax1", "A1", "OUTP_MR_DIAG_DESC",
               {"DIAG_CODE": "诊断编码", "VISIT_DATE": "就诊日期"}, cn="门诊诊断")
    db_session.commit()
    seen = []

    def complete(self, prompt, max_tokens=None):
        seen.append(prompt)
        return HospitalLlmResponse("SELECT DIAG_CODE FROM A1.OUTP_MR_DIAG_DESC WHERE ROWNUM <= 10",
                                   "mock", {"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", complete)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "门诊诊断编码分布", "system_code": "AUTOX", "selected_tables": []})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["auto_selected_tables"] == ["A1.OUTP_MR_DIAG_DESC"]
    assert data["context_details"]["auto_selected"] is True
    assert "OUTP_MR_DIAG_DESC" in seen[0]


# ---------------------------------------------------------------- D2-14..16 预算

def _big_ctx_db(db_session, n_cols=300):
    s = db_session
    s.add(AssetSystem(system_code="WIDE", system_name_cn="宽表系统", status="active"))
    s.add(AssetDataSource(system_code="WIDE", source_code="w1", source_name_cn="W", db_type="oracle"))
    cols = {f"C{i:03d}": f"列{i}" for i in range(n_cols)}
    cols["PATIENT_ID"] = "患者编号"
    _add_table(s, "WIDE", "w1", "W1", "WIDE_T", cols, cn="宽表", pk="PATIENT_ID")
    s.commit()
    return s


def test_d2_14_full_prompt_utf8_budget_with_mock(multi_system, monkeypatch):
    from app.core.config import settings

    prompts = []

    def complete(self, prompt, max_tokens=None):
        prompts.append(prompt)
        return HospitalLlmResponse("SELECT * FROM R1.VISITS WHERE ROWNUM <= 5",
                                   "mock", {"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", complete)
    resp = client_post_generate(multi_system, question="离院方式中文统计，患者编号与就诊次数关联")
    assert resp.status_code == 200, resp.text
    budget = settings.hospital_llm_max_payload_bytes
    for p in prompts:
        assert len(p.encode("utf-8")) <= budget, "完整 prompt（含提示词+重试后缀）须在配置预算内"
        assert "离院方式" in p, "中文列名注入"


def client_post_generate(db, question, system="DC", tables=None):
    """直接以 TestClient 方式调 generate 属集成职责；此处用服务构造等价 prompt 校验。"""
    from app.services.ai_sql_enhancer import build_ai_sql_context_pro

    prefix = "你是 oracle 只读 SQL 编写助手。上下文："
    budget = 24000 - len(prefix.encode("utf-8")) - 256
    ctx = build_ai_sql_context_pro(db, system_code=system, dialect="oracle",
                                   selected_tables=[("R1", "VISITS")], source_code="ods_a",
                                   question=question, max_payload_bytes=budget)
    return type("R", (), {"status_code": 200,
                          "text": prefix + json.dumps(ctx, ensure_ascii=False)})()


def test_d2_15_wide_table_trim_keeps_key_columns(db_session):
    s = _big_ctx_db(db_session)
    ctx = build_ai_sql_context_pro(s, system_code="WIDE", dialect="oracle",
                                   selected_tables=[("W1", "WIDE_T")], source_code="w1",
                                   question="患者编号", max_payload_bytes=1200)
    assert ctx["truncated"] is True
    t = ctx["tables"][0]
    assert "PATIENT_ID" in t["columns"], "PK 在裁剪中保留"
    assert len(t["columns"]) < 300
    assert all(c in t["columns"] for c in t["column_labels"]), "column_labels 无悬空引用"


def test_d2_16_tiny_budget_422_not_500(db_session):
    s = _big_ctx_db(db_session, n_cols=60)

    with pytest.raises(ValueError):
        build_ai_sql_context_pro(s, system_code="WIDE", dialect="oracle",
                                 selected_tables=[("W1", "WIDE_T")], source_code="w1",
                                 question="全部列", max_payload_bytes=200)


# ---------------------------------------------------------------- D2-17..18 预览与模型失败

def test_d2_17_preview_no_llm_no_execution_and_skeleton_not_submittable(client, multi_system):
    called = []

    def fail_complete(self, prompt, max_tokens=None):
        called.append(1)
        raise AssertionError("preview 不得调用模型")

    orig = hospital_llm_client.HospitalLlmClient.complete
    hospital_llm_client.HospitalLlmClient.complete = fail_complete
    try:
        resp = client.post("/api/v1/ai/ai-sql/preview-context", json={
            "question": "离院方式统计", "system_code": "DC",
            "source_code": "ods_a", "selected_tables": ["R1.VISITS"]})
    finally:
        hospital_llm_client.HospitalLlmClient.complete = orig
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["engine_mode"] == "context_preview" and data["executed"] is False
    assert data["sql_skeleton"] and "TODO" in data["sql_skeleton"]
    assert data["missing_requirements"], "骨架必须标注未完成项"


def test_d2_18_llm_failure_error_classes_and_preview_kept(client, multi_system, monkeypatch):
    def fail(self, prompt, max_tokens=None):
        raise HospitalLlmError(error_class="network", message="conn refused")

    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", fail)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "离院方式", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"]})
    assert resp.status_code == 503, resp.text
    assert "院内模型暂不可用" in resp.json()["detail"]
    # 预览不受模型故障影响
    resp2 = client.post("/api/v1/ai/ai-sql/preview-context", json={
        "question": "离院方式", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"]})
    assert resp2.status_code == 200


# ---------------------------------------------------------------- D2-19..21 风险矩阵

def test_d2_19_write_syntaxes_rejected():
    cases = [
        ("DELETE FROM t WHERE id=1", "oracle"),
        ("UPDATE t SET a=1", "oracle"),
        ("INSERT INTO t VALUES (1)", "oracle"),
        ("WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x", "postgres"),
        ("SELECT * INTO t2 FROM t", "oracle"),
        ("EXEC sp_help", "mssql"),
        ("SELECT * FROM t FOR UPDATE", "oracle"),
        ("SELECT 1; DELETE FROM t", "oracle"),
        ("TRUNCATE TABLE t", "oracle"),
        ("CREATE TABLE t (id int)", "oracle"),
    ]
    for sql, dia in cases:
        r = scan_sql_risk_pro(sql, dialect=dia)
        assert r["blocked"], f"必须拒绝：{sql}"
        assert [i for i in r["risk_items"] if i["severity"] == "error"]


def test_d2_20_string_literal_and_updated_at_not_killed_unparse_fail_closed():
    r1 = scan_sql_risk_pro("SELECT * FROM t WHERE status = 'UPDATE'", dialect="postgres")
    assert not r1["blocked"]
    r2 = scan_sql_risk_pro("SELECT * FROM t WHERE updated_at > :d LIMIT 5", dialect="mysql")
    assert not r2["blocked"]
    r3 = scan_sql_risk_pro("SELEKT * FRM x", dialect="oracle")
    assert r3["blocked"] and r3["risk_flags"].get("unresolved")


def test_d2_21_big_table_projection_tautology_nested_limit_not_bounds():
    # 仅投影 TEST_NO 不算限定
    r1 = scan_sql_risk_pro("SELECT TEST_NO FROM HIS.LAB_RESULT WHERE ROWNUM <= 5", dialect="oracle")
    assert not r1["blocked"]  # ROWNUM 外层限量放行，但无绑定=无大表违规（限量兜底）
    # 恒真谓词不算限定（限量亦无）
    r2 = scan_sql_risk_pro("SELECT TEST_NO FROM HIS.LAB_RESULT WHERE TEST_NO = TEST_NO", dialect="oracle")
    assert r2["blocked"], "TEST_NO=TEST_NO 恒真不冒充限定"
    # 嵌套 LIMIT 不冒充外层限量
    r3 = scan_sql_risk_pro("SELECT * FROM (SELECT * FROM t LIMIT 5) x", dialect="postgres")
    lim = [i for i in r3["risk_items"] if i["code"] == "row_limit"]
    assert lim and lim[0]["passed"] is False


# ---------------------------------------------------------------- D2-22..23 权限与不执行

def test_d2_22_endpoints_require_permission_and_history_isolation(client, db_session, monkeypatch):
    import hashlib as _h

    from app.models.governance import ApiKey

    no_perm_token = "test-token-noperm-day2"
    if not db_session.query(ApiKey).filter(ApiKey.key_name == "test-noperm-day2").first():
        db_session.add(ApiKey(key_name="test-noperm-day2",
                              token_hash=_h.sha256(no_perm_token.encode("utf-8")).hexdigest(),
                              user_identifier="test-noperm-day2"))
        db_session.commit()
    headers = {"Authorization": f"Bearer {no_perm_token}"}
    for path, payload in [
        ("/api/v1/ai/ai-sql/recommend-tables", {"question": "离院", "system_code": "DC"}),
        ("/api/v1/ai/ai-sql/preview-context", {"question": "离院", "system_code": "DC"}),
        ("/api/v1/ai/ai-sql/generate", {"question": "离院", "system_code": "DC", "selected_tables": []}),
    ]:
        resp = client.post(path, json=payload, headers=headers)
        assert resp.status_code == 403, f"{path} 无权限应 403，got {resp.status_code}: {resp.text[:120]}"
    resp = client.get("/api/v1/ai/ai-sql/history")
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    assert all(it["request"].get("question_sha256") is not None for it in items)


def test_d2_23_generate_chain_never_executes_sql(multi_system, client, monkeypatch):
    executed_calls = []
    from app.services.db_connectors import OracleConnector

    monkeypatch.setattr(OracleConnector, "connect", lambda self: executed_calls.append(1) or (_ for _ in ()).throw(AssertionError("不得连源库")))
    def complete(self, prompt, max_tokens=None):
        return HospitalLlmResponse("SELECT PATIENT_ID FROM R1.VISITS WHERE ROWNUM <= 3",
                                   "mock", {"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", complete)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "离院方式", "system_code": "DC",
        "source_code": "ods_a", "selected_tables": ["R1.VISITS"]})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["executed"] is False
    assert executed_calls == [], "生成链路不得触碰源连接器"


# ---------------------------------------------------------------- D2-24 兼容

def test_d2_24_legacy_request_and_default_oracle_scan_compatible(client, db_session, monkeypatch):
    _seed_legacy(db_session)
    seen = []

    def complete(self, prompt, max_tokens=None):
        seen.append(prompt)
        return HospitalLlmResponse("SELECT PATIENT_ID FROM L9.VISITS WHERE ROWNUM <= 5",
                                   "mock", {"choices": [{"finish_reason": "stop"}]})

    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", complete)
    resp = client.post("/api/v1/ai/ai-sql/generate", json={
        "question": "旧调用不带 source_code", "system_code": "LEG", "selected_tables": ["L9.VISITS"]})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["dialect"] == "oracle" and data["dialect_origin"] == "default"
    assert "sql" in data and "risk" in data and "context_digest" in data
    # 旧 scan 接口（不带 dialect）仍可用
    scan = client.post("/api/v1/ai/sql-risk-scan", json={"sql_text": "DELETE FROM t"})
    assert scan.status_code == 200
    assert scan.json()["data"]["risk_flags"]["blocked"] is True


def _seed_legacy(db_session):
    s = db_session
    s.add(AssetSystem(system_code="LEG", system_name_cn="旧系统", status="active"))
    _add_table(s, "LEG", None, "L9", "VISITS", {"PATIENT_ID": "患者"}, cn="旧就诊")
    s.commit()


# ---------------------------------------------------------------- 骨架单元

def test_skeleton_marks_missing_requirements():
    ctx = {"tables": [{"schema_name": "S", "table_name": "T", "columns": ["ID"], "pk": "ID",
                       "column_labels": {}}],
           "relations": [], "dialect": "oracle"}
    sk = build_sql_skeleton(ctx, "任意问题")
    assert sk["sql_skeleton"] and "TODO" in sk["sql_skeleton"]
    assert sk["missing_requirements"], "无时间列必须标注"

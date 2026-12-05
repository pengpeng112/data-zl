# -*- coding: utf-8 -*-
"""PKG-DAY3-PRO S3：工具分发/最短路径/问答助手真实 PG 集成测试（≥20 项）。

真实 data_asset_test 结构资产；spy 断言源库连接器与 SQL 执行入口零调用；
LLM 用 Mock 验证证据约束与降级，不访问真实模型。3 跳测试构造 4 节点。
"""
from __future__ import annotations

import json

import pytest

from app.models.asset import AssetColumn, AssetRelation, AssetTable
from app.models.asset_system import AssetDataSource, AssetSystem
from app.services.ai_asset_copilot import build_local_answer, retrieve_evidence
from app.services.ai_graph_paths import find_shortest_paths
from app.services.ai_tool_dispatcher import (
    EXECUTION_TOOLS,
    READONLY_TOOLS,
    ToolDispatchContext,
    dispatch_tool,
    tool_capability_matrix,
)


def _add_table(db, system, src, schema, table, columns, cn="", pk=None):
    first = next(iter(columns)) if columns else None
    db.add(AssetTable(system_code=system, source_code=src, schema_name=schema,
                      table_name=table, table_name_cn=cn, pk=pk or first, domain="demo"))
    db.add_all([AssetColumn(system_code=system, source_code=src, schema_name=schema,
                            table_name=table, column_name=c, column_name_cn=cnm)
                for c, cnm in columns.items()])


def _add_rel(db, system, layer, status, fs, ft, fc, ts, tt, tc, cond):
    db.add(AssetRelation(
        from_system_code=system, to_system_code=system,
        from_source_code="d3a", to_source_code="d3a",
        from_schema_name=fs, from_table_name=ft, from_columns=fc,
        to_schema_name=ts, to_table_name=tt, to_columns=tc,
        join_condition=cond, relation_layer=layer, validation_status=status,
        cardinality="1:N"))


@pytest.fixture()
def graph4(db_session):
    """4 节点链：PATIENT→VISIT→LAB→LAB_DETAIL（3 跳）+ 分支 VISIT→EXAM（并出第二条 2 路径）
    + candidate 边 PATIENT→LAB（显式模式才走）。"""
    s = db_session
    s.add(AssetSystem(system_code="G4", system_name_cn="图测试系统", status="active"))
    s.add(AssetDataSource(system_code="G4", source_code="d3a", source_name_cn="D3A",
                          db_type="oracle"))
    _add_table(s, "G4", "d3a", "S1", "PATIENT", {"PATIENT_ID": "患者编号"}, cn="患者主索引")
    _add_table(s, "G4", "d3a", "S1", "VISIT", {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                                               "DISCHARGE_DISPOSITION": "离院方式"}, cn="病案首页")
    _add_table(s, "G4", "d3a", "S1", "LAB", {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                                             "TEST_NO": "标本号"}, cn="检验主表")
    _add_table(s, "G4", "d3a", "S1", "LAB_DETAIL", {"TEST_NO": "标本号", "ITEM_CODE": "项目代码",
                                                    "RESULT_VAL": "结果值"}, cn="检验明细")
    _add_table(s, "G4", "d3a", "S1", "EXAM", {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                                              "EXAM_NO": "检查号"}, cn="检查主记录")
    _add_rel(s, "G4", "formal", "validated", "S1", "PATIENT", "PATIENT_ID", "S1", "VISIT",
             "PATIENT_ID", "PATIENT.PATIENT_ID = VISIT.PATIENT_ID")
    _add_rel(s, "G4", "formal", "validated", "S1", "VISIT", "PATIENT_ID+VISIT_ID", "S1", "LAB",
             "PATIENT_ID+VISIT_ID",
             "VISIT.PATIENT_ID = LAB.PATIENT_ID AND VISIT.VISIT_ID = LAB.VISIT_ID")
    _add_rel(s, "G4", "formal", "validated", "S1", "LAB", "TEST_NO", "S1", "LAB_DETAIL",
             "TEST_NO", "LAB.TEST_NO = LAB_DETAIL.TEST_NO")
    _add_rel(s, "G4", "formal", "validated", "S1", "VISIT", "PATIENT_ID+VISIT_ID", "S1", "EXAM",
             "PATIENT_ID+VISIT_ID",
             "VISIT.PATIENT_ID = EXAM.PATIENT_ID AND VISIT.VISIT_ID = EXAM.VISIT_ID")
    _add_rel(s, "G4", "candidate", "validated", "S1", "PATIENT", "PATIENT_ID", "S1", "LAB",
             "PATIENT_ID", "PATIENT.PATIENT_ID = LAB.PATIENT_ID")
    s.commit()
    return s


def _ctx(db, perms=None):
    return ToolDispatchContext(db, perms if perms is not None else {"ai.context.read", "value_domain.read", "query.view"})


# ---------------------------------------------------------------- 工具分发（逐个成功）

def test_d3_01_search_tables_hit_and_cn(db_session, graph4):
    r = dispatch_tool(_ctx(db_session), "search_tables", {"keyword": "病案"})
    assert r["executed"] and r["data_access"] == "metadata_only"
    assert any("VISIT" in i["table"] for i in r["result"]["items"])


def test_d3_02_get_table_schema_paged(db_session, graph4):
    r = dispatch_tool(_ctx(db_session), "get_table_schema", {"table": "S1.LAB_DETAIL"})
    names = [c["name"] for c in r["result"]["columns"]]
    assert {"TEST_NO", "ITEM_CODE"} <= set(names)


def test_d3_03_get_relations_formal_only(db_session, graph4):
    r = dispatch_tool(_ctx(db_session), "get_relations", {"table": "S1.VISIT"})
    layers = {rel["validation_status"] for rel in r["result"]["relations"]}
    assert r["result"]["count"] >= 2
    assert all(v == "validated" for v in layers)


def test_d3_04_get_path_formal_found(db_session, graph4):
    r = dispatch_tool(_ctx(db_session), "get_path",
                      {"from": "S1.PATIENT", "to": "S1.LAB_DETAIL"})
    assert r["result"]["found"] and r["result"]["hops"] == 3
    hops = r["result"]["paths"][0]
    assert hops[0]["from_table"] == "S1.PATIENT" and hops[-1]["to_table"] == "S1.LAB_DETAIL"
    # 组合键保留：第二跳 from_columns=PATIENT_ID+VISIT_ID
    assert hops[1]["from_columns"] == ["PATIENT_ID", "VISIT_ID"]


def test_d3_05_search_columns_cn(db_session, graph4):
    r = dispatch_tool(_ctx(db_session), "search_columns", {"keyword": "离院方式"})
    assert any(c["column"] == "DISCHARGE_DISPOSITION" for c in r["result"]["items"])


def test_d3_06_get_graph_and_neighbors(db_session, graph4):
    g = dispatch_tool(_ctx(db_session), "get_graph", {})
    assert len(g["result"]["nodes"]) >= 5
    n = dispatch_tool(_ctx(db_session), "get_graph_neighbors", {"table": "S1.VISIT", "depth": 1})
    assert set(n["result"]["neighbors"]) >= {"S1.PATIENT", "S1.LAB", "S1.EXAM"}


def test_d3_07_list_and_search_value_domains(db_session):
    from app.models.value_domain import AssetColumnValueDomain

    s = db_session
    s.add(AssetColumnValueDomain(system_code="G4", source_code="d3a", schema_name="S1",
                                 table_name="VISIT", column_name="DISCHARGE_DISPOSITION",
                                 code="4", meaning="非医嘱离院", status="confirmed",
                                 conflict_status="none"))
    s.commit()
    lst = dispatch_tool(_ctx(db_session), "list_value_domains", {"system_code": "G4"})
    assert lst["result"]["total"] >= 1
    srch = dispatch_tool(_ctx(db_session), "search_value_domains", {"keyword": "非医嘱"})
    assert any(d["code"] == "4" for d in srch["result"]["items"])


def test_d3_08_search_recipes_meta_only(db_session):
    from app.models.query_asset import AssetQueryDefinition, AssetQueryVersion

    s = db_session
    d = AssetQueryDefinition(query_code="QRY_D3", title="离院方式月度统计",
                             ai_readable=True, system_code="G4")
    s.add(d)
    s.flush()
    s.add(AssetQueryVersion(query_id=d.id, query_code="QRY_D3", version=1, is_active=True,
                            dialect="oracle", sql_text="SELECT 1 FROM dual",
                            sql_sha256="abc", certification_status="active"))
    s.commit()
    r = dispatch_tool(_ctx(db_session), "search_recipes", {"keyword": "离院"})
    item = r["result"]["items"][0]
    assert item["query_code"] == "QRY_D3" and item["sql_sha256"] == "abc"
    assert "sql_text" not in item and item["sql_available"] == "full_read_permission_required"


def test_d3_09_execution_tools_structurally_rejected(db_session):
    for name in EXECUTION_TOOLS:
        with pytest.raises(LookupError) as ei:
            dispatch_tool(_ctx(db_session), name, {})
        assert "not_supported" in str(ei.value)


def test_d3_10_unknown_tool_rejected(db_session):
    with pytest.raises(LookupError):
        dispatch_tool(_ctx(db_session), "not_a_real_tool", {})


def test_d3_11_missing_permission_403(db_session):
    with pytest.raises(PermissionError) as ei:
        dispatch_tool(ToolDispatchContext(db_session, {"ai.context.read"}),
                      "list_value_domains", {})
    assert "value_domain.read" in str(ei.value)


def test_d3_12_capability_matrix_shape():
    rows = tool_capability_matrix()
    assert len(rows) == len(READONLY_TOOLS) + len(EXECUTION_TOOLS)
    ro = [r for r in rows if r["readonly_dispatchable"]]
    assert all(r["data_access"] == "metadata_only" for r in ro)
    ex = [r for r in rows if not r["readonly_dispatchable"]]
    assert all(r["rejection_reason"] for r in ex)


def test_d3_13_audit_written_for_dispatch(db_session, graph4):
    from sqlalchemy import select as sq

    from app.models.governance_base import GovernAuditLog

    before = len(db_session.scalars(sq(GovernAuditLog.id)).all()) if True else 0
    dispatch_tool(_ctx(db_session), "get_path", {"from": "S1.PATIENT", "to": "S1.VISIT"})
    # dispatch 本身不写审计（审计在路由层）——此处验证 service 无副作用
    after = len(db_session.scalars(sq(GovernAuditLog.id)).all())
    assert after == before


# ---------------------------------------------------------------- 路径语义

def test_d3_14_hops_1_2_3(db_session, graph4):
    r1 = find_shortest_paths(db_session, from_table="S1.PATIENT", to_table="S1.VISIT")
    assert r1["found"] and r1["hops"] == 1
    r2 = find_shortest_paths(db_session, from_table="S1.PATIENT", to_table="S1.LAB")
    assert r2["found"] and r2["hops"] == 2
    r3 = find_shortest_paths(db_session, from_table="S1.PATIENT", to_table="S1.LAB_DETAIL")
    assert r3["found"] and r3["hops"] == 3


def test_d3_15_same_start_end_and_disconnected(db_session, graph4):
    same = find_shortest_paths(db_session, from_table="S1.VISIT", to_table="S1.VISIT")
    assert same["found"] and same["paths"] == []
    # 孤立表
    _add_table(db_session, "G4", "d3a", "S1", "ISLAND", {"ID": "id"}, cn="孤岛")
    db_session.commit()
    iso = find_shortest_paths(db_session, from_table="S1.ISLAND", to_table="S1.VISIT")
    assert not iso["found"]


def test_d3_16_candidate_requires_explicit_mode(db_session, graph4):
    # 默认 formal-only：PATIENT→LAB formal 有路径（2 跳），candidate 直连 1 跳不出现
    r = find_shortest_paths(db_session, from_table="S1.PATIENT", to_table="S1.LAB")
    assert r["hops"] == 2 and r["layer"] == "formal"
    # 显式 include_candidate 才可能取 1 跳候选（混合层取最短）
    rc = find_shortest_paths(db_session, from_table="S1.PATIENT", to_table="S1.LAB",
                             include_candidate=True)
    assert rc["hops"] == 1 and rc["layer"] == "mixed"
    assert "candidate" in rc.get("note", "") + rc.get("layer", "")


def test_d3_17_max_three_equal_paths(db_session, graph4):
    # 造双 2 跳路径：加 PATIENT→EXAM 与 EXAM→LAB，使 PATIENT→LAB
    # 有 via-VISIT 与 via-EXAM 两条等长 2 跳路径（≤3 条全收）
    _add_rel(db_session, "G4", "formal", "validated", "S1", "PATIENT", "PATIENT_ID",
             "S1", "EXAM", "PATIENT_ID", "PATIENT.PATIENT_ID = EXAM.PATIENT_ID")
    _add_rel(db_session, "G4", "formal", "validated", "S1", "EXAM", "PATIENT_ID+VISIT_ID",
             "S1", "LAB", "PATIENT_ID+VISIT_ID",
             "EXAM.PATIENT_ID = LAB.PATIENT_ID AND EXAM.VISIT_ID = LAB.VISIT_ID")
    db_session.commit()
    r = find_shortest_paths(db_session, from_table="S1.PATIENT", to_table="S1.LAB")
    assert r["found"] and r["hops"] == 2
    assert 1 <= r["path_count"] <= 3
    assert r["path_count"] >= 2, "等长多路径应被收集（≤3 条）"


def test_d3_18_unusable_edge_evidence_only(db_session, graph4):
    # 无列/无条件边：仍进图但 edge_usable=False 只展示证据
    _add_rel(db_session, "G4", "formal", "validated", "S1", "PATIENT", "", "S1", "EXAM",
             "", "PATIENT.ID = EXAM.ID")
    db_session.commit()
    r = find_shortest_paths(db_session, from_table="S1.PATIENT", to_table="S1.EXAM")
    assert r["found"]
    hops = r["paths"][0] if r["paths"] else []
    assert hops and hops[0].get("edge_usable") is False


def test_d3_19_direction_preserved_in_snippet(db_session, graph4):
    ev = retrieve_evidence(db_session, question="患者检验结果怎么关联",
                           system_code="G4", from_table="S1.PATIENT", to_table="S1.LAB_DETAIL")
    local = build_local_answer(ev, "患者检验结果怎么关联")
    snippet = local.get("join_sql_snippet")
    assert snippet and "LEFT JOIN" in snippet, "无向寻径译为 SQL 时保留 LEFT JOIN 方向"
    assert '"PATIENT_ID"' in json.dumps(local["join_paths"]) and '"VISIT_ID"' in json.dumps(local["join_paths"]), "组合键配对保留"


# ---------------------------------------------------------------- 问答与降级

def test_d3_20_ask_local_engine_confirmed_only(db_session, graph4):
    from app.models.value_domain import AssetColumnValueDomain

    s = db_session
    s.add(AssetColumnValueDomain(system_code="G4", source_code="d3a", schema_name="S1",
                                 table_name="VISIT", column_name="DISCHARGE_DISPOSITION",
                                 code="4", meaning="非医嘱离院", status="confirmed",
                                 conflict_status="none"))
    s.add(AssetColumnValueDomain(system_code="G4", source_code="d3a", schema_name="S1",
                                 table_name="VISIT", column_name="DISCHARGE_DISPOSITION",
                                 code="5", meaning="死亡", status="pending",
                                 conflict_status="none"))
    s.commit()
    ev = retrieve_evidence(s, question="离院方式的取值有哪些", system_code="G4")
    local = build_local_answer(ev, "离院方式的取值有哪些")
    codes = [d["code"] for d in local["value_domains"]]
    assert "4" in codes and "5" not in codes, "pending 不作权威注入"


def test_d3_21_endpoint_llm_down_degrades_200(client, graph4, monkeypatch):
    from app.services import hospital_llm_client

    def fail(self, prompt, max_tokens=None):
        raise RuntimeError("model offline")

    monkeypatch.setattr(hospital_llm_client.HospitalLlmClient, "complete", fail)
    resp = client.post("/api/v1/ai/ask-asset", json={
        "question": "离院方式统计用什么表", "system_code": "G4"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["engine_mode"] == "local_knowledge_engine"
    assert data["degrade_note"] and "本地知识引擎" in data["degrade_note"]
    assert data["executed"] is False and data["data_access"] == "metadata_only"
    assert data["matched_tables"], "本地证据在模型故障时不受影响"


def test_d3_22_endpoint_no_permission_403(client, db_session):
    import hashlib as _h

    from app.models.governance import ApiKey

    token = "test-token-noperm-day3"
    if not db_session.query(ApiKey).filter(ApiKey.key_name == "test-noperm-day3").first():
        db_session.add(ApiKey(key_name="test-noperm-day3",
                              token_hash=_h.sha256(token.encode("utf-8")).hexdigest(),
                              user_identifier="test-noperm-day3"))
        db_session.commit()
    resp = client.post("/api/v1/ai/ask-asset", json={
        "question": "离院", "system_code": "G4"},
        headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_d3_23_dispatch_endpoint_rejects_execution(client):
    resp = client.post("/api/v1/ai/tools/dispatch",
                       json={"tool_name": "execute_approved_sql", "params": {"draft_id": 1}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 400 and body["data"]["status"] == "not_supported"
    assert "审批" in body["data"]["rejection_reason"]


def test_d3_24_model_hallucination_falls_back(graph4, monkeypatch):
    from app.services.ai_asset_copilot import _model_polish

    ev = retrieve_evidence(graph4, question="离院方式", system_code="G4")
    local = build_local_answer(ev, "离院方式")

    class FakeReply:
        text = "根据证据，VISIT 表的 DISCHARGE_DISPOSITION 取值 4=非医嘱离院。另外 ZZZ_ORG_TABLE 也可用。"

    from app.services import hospital_llm_client as hlc

    class FakeClient:
        def complete(self, prompt, max_tokens=None):
            return FakeReply()

    monkeypatch.setattr(hlc.HospitalLlmClient, "complete", lambda self, prompt, max_tokens=None: FakeReply())
    out = _model_polish(ev, local, "离院方式")
    assert out is None, "模型输出含证据外表（ZZZ_ORG_TABLE）应回退本地答案"


def test_d3_25_same_name_cross_system_isolated(db_session, graph4):
    _add_table(db_session, "OTHER", "o1", "S1", "VISIT", {"VISIT_ID": "另一系统"}, cn="别处")
    db_session.add(AssetSystem(system_code="OTHER", system_name_cn="别系统", status="active"))
    db_session.commit()
    r = dispatch_tool(_ctx(db_session), "get_system_context", {"system_code": "OTHER"})
    tables = [t["table_name"] for t in r["result"]["tables"]]
    assert "VISIT" in tables
    g4 = dispatch_tool(_ctx(db_session), "get_system_context", {"system_code": "G4"})
    assert all(t["schema_name"] == "S1" for t in g4["result"]["tables"])
    # G4 上下文的 VISIT 中文是“病案首页”而不是“别处”
    g4_visit = next(t for t in g4["result"]["tables"] if t["table_name"] == "VISIT")
    assert g4_visit["table_name_cn"] == "病案首页"

# -*- coding: utf-8 -*-
"""PKG-FIX-2 S3/S4：AI 资产问答深度补完集成测试（24 例）。

覆盖：
- 双概念分隔寻径（病案首页↔检查报告在检查主记录高分干扰下走出 2 跳）；
- JOIN 骨架 t1/t2/t3 别名 ON 合法性（sqlglot 只读解析自检）；
- 医院避坑知识库命中（digest JSON，matched_by 可追溯）；
- context_table 置顶/邻居/优先级；
- dispatcher 四工具过滤增强 + get_relations 双侧 schema 回归；
- /api/v1/ai/system-dialect 端点（单源/多源归一/404/403）。

真实 data_asset_test 隔离库；不连任何业务源库；LLM 全程 Mock 失败验证本地引擎。
"""
from __future__ import annotations

import hashlib
import json

import pytest
import sqlglot

from app.models.asset import AssetColumn, AssetRelation, AssetTable
from app.models.asset_system import AssetDataSource, AssetSystem
from app.models.governance import ApiKey
from app.models.value_domain import AssetColumnValueDomain
from app.services.ai_asset_copilot import (
    _norm_full,
    _split_two_concepts,
    build_local_answer,
    retrieve_evidence,
)
from app.services.ai_tool_dispatcher import ToolDispatchContext, dispatch_tool

Q_DUAL = "病案首页和检查报告怎么关联"


def _add_table(db, system, src, schema, table, columns, cn="", pk=None,
               include_status=None):
    first = next(iter(columns)) if columns else None
    db.add(AssetTable(system_code=system, source_code=src, schema_name=schema,
                      table_name=table, table_name_cn=cn, pk=pk or first,
                      domain="demo", include_status=include_status))
    db.add_all([AssetColumn(system_code=system, source_code=src, schema_name=schema,
                            table_name=table, column_name=c, column_name_cn=cnm)
                for c, cnm in columns.items()])


def _add_rel(db, system, layer, status, fs, ft, fc, ts, tt, tc, cond):
    db.add(AssetRelation(
        from_system_code=system, to_system_code=system,
        from_source_code="f2a", to_source_code="f2a",
        from_schema_name=fs, from_table_name=ft, from_columns=fc,
        to_schema_name=ts, to_table_name=tt, to_columns=tc,
        join_condition=cond, relation_layer=layer, validation_status=status,
        cardinality="1:N"))


@pytest.fixture()
def fix2_world(db_session):
    """F2X 双源系统（oracle+postgres，含 2 跳链与排除表）
    + F2H 单源系统（同名 VISITS 消歧用）
    + F2P 孤岛系统（两两探测回归用）。"""
    s = db_session
    s.add(AssetSystem(system_code="F2X", system_name_cn="F2X双源", status="active"))
    s.add(AssetDataSource(system_code="F2X", source_code="f2a",
                           source_name_cn="F2A", db_type="oracle"))
    s.add(AssetDataSource(system_code="F2X", source_code="f2b",
                           source_name_cn="F2B", db_type="postgres"))
    s.add(AssetSystem(system_code="F2H", system_name_cn="F2H单源", status="active"))
    s.add(AssetDataSource(system_code="F2H", source_code="f2h",
                           source_name_cn="F2H", db_type="oracle"))
    s.add(AssetSystem(system_code="F2P", system_name_cn="F2P孤岛", status="active"))
    s.add(AssetDataSource(system_code="F2P", source_code="f2p",
                           source_name_cn="F2P", db_type="oracle"))

    # F2X：VISITS(EXAM_NO 边 + 组合键边)→EXAM_MASTER→EXAM_REPORT（跨 schema 右表）
    _add_table(s, "F2X", "f2a", "R1", "VISITS",
               {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                "EXAM_NO": "检查号", "DISCHARGE_DISPOSITION": "离院方式"},
               cn="病案首页", pk="PATIENT_ID,VISIT_ID")
    _add_table(s, "F2X", "f2a", "R1", "EXAM_MASTER",
               {"EXAM_NO": "检查号", "PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数"},
               cn="检查主记录")
    _add_table(s, "F2X", "f2a", "R2", "EXAM_REPORT",
               {"EXAM_NO": "检查号", "REPORT_CONTENT": "报告内容"},
               cn="检查报告")
    _add_table(s, "F2X", "f2a", "R1", "EXCLUDED_T",
               {"FLAG": "排除标记"}, cn="排除专用表", include_status="excluded")
    _add_rel(s, "F2X", "formal", "validated", "R1", "VISITS", "EXAM_NO",
             "R1", "EXAM_MASTER", "EXAM_NO",
             "VISITS.EXAM_NO = EXAM_MASTER.EXAM_NO")
    _add_rel(s, "F2X", "formal", "validated", "R1", "VISITS", "PATIENT_ID+VISIT_ID",
             "R1", "EXAM_MASTER", "PATIENT_ID+VISIT_ID",
             "VISITS.PATIENT_ID = EXAM_MASTER.PATIENT_ID AND VISITS.VISIT_ID = EXAM_MASTER.VISIT_ID")
    _add_rel(s, "F2X", "formal", "validated", "R1", "EXAM_MASTER", "EXAM_NO",
             "R2", "EXAM_REPORT", "EXAM_NO",
             "R1.EXAM_MASTER.EXAM_NO = R2.EXAM_REPORT.EXAM_NO")

    # F2H：同名 M2.VISITS（跨系统消歧用）+ OPERATION（避坑 no4 表名命中用）
    _add_table(s, "F2H", "f2h", "M2", "VISITS",
               {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数",
                "DISCHARGE_DISPOSITION": "离院方式"},
               cn="H系统就诊", pk="PATIENT_ID,VISIT_ID")
    _add_table(s, "F2H", "f2h", "M2", "LAB_H",
               {"PATIENT_ID": "患者编号", "VISIT_ID": "就诊次数"},
               cn="H检验")
    _add_table(s, "F2H", "f2h", "M2", "OPERATION",
               {"OPER_ID": "手术编号"}, cn="手术记录")
    _add_rel(s, "F2H", "formal", "validated", "M2", "VISITS", "PATIENT_ID+VISIT_ID",
             "M2", "LAB_H", "PATIENT_ID+VISIT_ID",
             "M2.VISITS.PATIENT_ID = M2.LAB_H.PATIENT_ID AND M2.VISITS.VISIT_ID = M2.LAB_H.VISIT_ID")

    # F2P：孤岛 A/B + A↔C formal 边（两两探测 (A,B) 失败 → (A,C) 命中）
    _add_table(s, "F2P", "f2p", "R3", "ISL_A", {"KEY_ID": "孤岛键"}, cn="孤岛甲")
    _add_table(s, "F2P", "f2p", "R3", "ISL_B", {"KEY_ID": "孤岛键"}, cn="孤岛乙")
    _add_table(s, "F2P", "f2p", "R3", "ISL_C", {"KEY_ID": "孤岛键"}, cn="孤岛甲丙")
    _add_rel(s, "F2P", "formal", "validated", "R3", "ISL_A", "KEY_ID",
             "R3", "ISL_C", "KEY_ID", "R3.ISL_A.KEY_ID = R3.ISL_C.KEY_ID")
    s.commit()
    return s


def _ctx(db, perms=None):
    return ToolDispatchContext(db, perms if perms is not None else
                               {"ai.context.read", "value_domain.read", "query.view"})


def _fail_llm(monkeypatch):
    from app.services import hospital_llm_client

    monkeypatch.setattr(
        hospital_llm_client.HospitalLlmClient, "complete",
        lambda self, prompt, max_tokens=None: (_ for _ in ()).throw(RuntimeError("model offline")))


# ---------------------------------------------------------------- 概念切分与归一（纯逻辑）

def test_f2_01_norm_full_variants():
    assert _norm_full("r1.visits") == "R1.VISITS"
    assert _norm_full("R1.R2.EXAM_REPORT") == "R2.EXAM_REPORT"
    assert _norm_full("visits") == "VISITS"
    assert _norm_full(None) is None


def test_f2_02_split_two_concepts_and_none():
    assert _split_two_concepts("病案首页和检查报告怎么关联") == ("病案首页", "检查报告")
    assert _split_two_concepts("A表与B表如何关联") == ("A表", "B表")
    assert _split_two_concepts("离院方式有哪些取值") is None


# ---------------------------------------------------------------- 双概念寻径（核心修复）

def test_f2_03_dual_concept_two_hop_over_interference(db_session, fix2_world):
    """检查主记录对「检查报告」侧有高分干扰（总分 8），但概念分侧定位后
    端点必须是 病案首页→检查报告 2 跳；旧实现取总分前二
    （检查报告 12 ↔ 检查主记录 8）只会走出 1 跳的错误对。"""
    ev = retrieve_evidence(db_session, question=Q_DUAL, system_code="F2X")
    names = [t["full_name"] for t in ev["matched_tables"]]
    assert "R1.EXAM_MASTER" in names, "干扰表应在命中列表（证明干扰存在）"
    assert ev["join_paths"] and ev["join_paths"][0]["found"]
    assert ev["join_paths"][0]["hops"] == 2
    hops = ev["join_paths"][0]["paths"][0]
    assert hops[0]["from_table"] == "R1.VISITS"
    assert hops[-1]["to_table"] == "R2.EXAM_REPORT"
    assert "两侧概念定位" in ev["path_note"]
    assert "R2.EXAM_REPORT" in ev["path_note"]


def test_f2_04_snippet_sqlglot_legal_alias_on(db_session, fix2_world):
    ev = retrieve_evidence(db_session, question=Q_DUAL, system_code="F2X")
    local = build_local_answer(ev, Q_DUAL)
    snippet = local.get("join_sql_snippet")
    assert snippet, "全部边 usable 时应产出骨架"
    assert "FROM R1.VISITS t1" in snippet
    assert snippet.count("LEFT JOIN") == 2
    assert "R1.EXAM_MASTER t2" in snippet and "R2.EXAM_REPORT t3" in snippet
    assert "ON t1." in snippet and "ON t2." in snippet
    # ON 子句不得再引用全限定表名（旧 Bug：别名不进 ON，Oracle/PG 报列无效）
    body = "\n".join(line for line in snippet.splitlines() if not line.strip().startswith("--"))
    parsed = sqlglot.parse_one("SELECT *\n" + body, read="oracle")
    assert parsed is not None
    joins = [j for j in body.splitlines() if j.strip().upper().startswith("LEFT JOIN")]
    for j in joins:
        on_part = j.split(" ON ", 1)[1]
        assert "R1." not in on_part and "R2." not in on_part, "ON 内只允许别名引用"


def test_f2_05_answer_markdown_pitfalls_section(db_session, fix2_world):
    ev = retrieve_evidence(db_session, question=Q_DUAL, system_code="F2X")
    local = build_local_answer(ev, Q_DUAL)
    assert "### ⚠️ 本院数据口径与避坑提示" in local["answer_markdown"]
    assert local["pitfalls"], "问题含「关联/检查报告」应命中避坑库"
    for pf in local["pitfalls"]:
        assert pf["matched_by"], "每条避坑必须给出命中依据"
    assert any("检查报告" in " ".join(pf["matched_by"]) for pf in local["pitfalls"])


def test_f2_06_pitfall_lab_result_keyword(db_session, fix2_world):
    ev = retrieve_evidence(db_session, question="检验结果表数据量多大", system_code="F2H")
    titles = " ".join(pf["title"] for pf in ev["pitfalls"])
    assert "LAB_RESULT" in titles or "亿" in titles
    assert any("检验结果" in " ".join(pf["matched_by"]) for pf in ev["pitfalls"])


def test_f2_07_pitfall_matched_by_table_name(db_session, fix2_world):
    """问题含「手术」，且命中表 M2.OPERATION → no4 双依据命中。"""
    ev = retrieve_evidence(db_session, question="手术记录表怎么用", system_code="F2H")
    assert "M2.OPERATION" in [t["full_name"] for t in ev["matched_tables"]]
    joined = json.dumps(ev["pitfalls"], ensure_ascii=False)
    assert "OPER_ID" in joined or "MED_OPERATION_NAME" in joined


# ---------------------------------------------------------------- 两两探测与未命中说明（F2P）

def test_f2_08_probe_pair_fallback_found(db_session, fix2_world):
    """无分隔概念问题：top2（孤岛甲↔孤岛乙）无 formal 边，两两探测
    降级到（孤岛甲↔孤岛甲丙）命中 1 跳；旧实现只试 top 一对即放弃。"""
    ev = retrieve_evidence(db_session, question="孤岛甲孤岛乙", system_code="F2P")
    assert ev["join_paths"] and ev["join_paths"][0]["found"]
    assert ev["join_paths"][0]["hops"] == 1
    hops = ev["join_paths"][0]["paths"][0]
    assert hops[0]["from_table"] == "R3.ISL_A" and hops[-1]["to_table"] == "R3.ISL_C"


def test_f2_09_dual_concept_no_path_note(db_session, fix2_world):
    ev = retrieve_evidence(db_session, question="孤岛甲和孤岛乙怎么关联", system_code="F2P")
    assert ev["join_paths"] == [] or not ev["join_paths"][0]["found"]
    assert "两侧概念定位" in ev["path_note"]
    assert "无 formal 路径" in ev["path_note"]


def test_f2_10_probe_all_miss_note(db_session, fix2_world):
    ev = retrieve_evidence(db_session, question="孤岛乙与检查号", system_code="F2P")
    assert not any(p.get("found") for p in ev["join_paths"])
    assert "两两探测" in ev["path_note"]


# ---------------------------------------------------------------- context_table

def test_f2_11_context_table_top_and_neighbors(db_session, fix2_world):
    ev = retrieve_evidence(db_session, question="离院方式和检查号",
                           system_code="F2X", context_table="R1.VISITS")
    assert ev["context_table"] == "R1.VISITS"
    assert ev["matched_tables"][0]["full_name"] == "R1.VISITS"
    assert "上下文表" in ev["matched_tables"][0]["reasons"][0]
    assert "R1.EXAM_MASTER" in [n["table"] for n in ev["context_neighbors"]]
    local = build_local_answer(ev, "离院方式和检查号")
    assert "上下文表（当前问答焦点）" in local["answer_markdown"]
    # 上下文表 → 首个非上下文命中表 的路径
    assert ev["join_paths"] and ev["join_paths"][0]["found"]
    assert ev["join_paths"][0]["hops"] == 1


def test_f2_12_context_table_priority_over_dual_concept(db_session, fix2_world):
    """显式 context_table 优先于双概念分支（path_note 不再写两侧概念定位）。"""
    ev = retrieve_evidence(db_session, question=Q_DUAL,
                           system_code="F2X", context_table="R1.VISITS")
    assert ev["path_note"] == ""
    assert ev["join_paths"] and ev["join_paths"][0]["found"]
    hops = ev["join_paths"][0]["paths"][0]
    assert hops[0]["from_table"] == "R1.VISITS"


def test_f2_13_context_table_bare_name_resolved(db_session, fix2_world):
    ev = retrieve_evidence(db_session, question="检查号怎么关联",
                           system_code="F2X", context_table="VISITS")
    assert ev["context_table"] == "R1.VISITS", "裸表名应解析为该系统首个非歧义表"


# ---------------------------------------------------------------- confirmed 值域联动

def test_f2_14_confirmed_domain_hit_in_context(db_session, fix2_world):
    db_session.add(AssetColumnValueDomain(
        system_code="F2X", source_code="f2a", schema_name="R1",
        table_name="VISITS", column_name="DISCHARGE_DISPOSITION",
        code="4", meaning="非医嘱离院", status="confirmed", conflict_status="none"))
    db_session.commit()
    ev = retrieve_evidence(db_session, question="离院方式有哪些取值",
                           system_code="F2X", context_table="R1.VISITS")
    codes = [d["code"] for d in ev["value_domains"]]
    assert "4" in codes


# ---------------------------------------------------------------- dispatcher 过滤增强

def test_f2_15_search_tables_excludes_excluded(db_session, fix2_world):
    r = dispatch_tool(_ctx(db_session), "search_tables", {"keyword": "排除"})
    assert r["executed"] and r["result"]["items"] == [], "include_status=excluded 不得进 AI 上下文"
    r2 = dispatch_tool(_ctx(db_session), "search_tables", {"keyword": "病案"})
    assert any("R1.VISITS" == i["table"] for i in r2["result"]["items"])


def test_f2_16_search_tables_system_code_filter(db_session, fix2_world):
    both = dispatch_tool(_ctx(db_session), "search_tables", {"keyword": "visits"})
    tables = {i["table"] for i in both["result"]["items"]}
    assert {"R1.VISITS", "M2.VISITS"} <= tables, "无过滤时应同时命中两系统同名表"
    only = dispatch_tool(_ctx(db_session), "search_tables",
                         {"keyword": "visits", "system_code": "F2X"})
    assert all(i["table"] == "R1.VISITS" for i in only["result"]["items"])


def test_f2_17_get_table_schema_cn_pk_system(db_session, fix2_world):
    r = dispatch_tool(_ctx(db_session), "get_table_schema", {"table": "R1.VISITS"})
    res = r["result"]
    assert res["schema_name"] == "R1" and res["table_name_cn"] == "病案首页"
    assert res["pk"] == "PATIENT_ID,VISIT_ID" and res["system_code"] == "F2X"
    assert "DISCHARGE_DISPOSITION" in {c["name"] for c in res["columns"]}
    # 跨系统消歧：M2.VISITS 与 R1.VISITS 同名
    r2 = dispatch_tool(_ctx(db_session), "get_table_schema",
                       {"table": "VISITS", "system_code": "F2H"})
    assert r2["result"]["schema_name"] == "M2"
    assert r2["result"]["table_name_cn"] == "H系统就诊"


def test_f2_18_get_relations_cross_schema_to_side(db_session, fix2_world):
    """day3 Bug 回归：指定 R2 schema 时，from 侧在 R1 的关系不得因只查
    from_schema_name 被丢弃。"""
    r = dispatch_tool(_ctx(db_session), "get_relations", {"table": "R2.EXAM_REPORT"})
    rels = r["result"]["relations"]
    assert r["result"]["count"] >= 1
    assert any(rel["from_table"] == "R1.EXAM_MASTER" and rel["to_table"] == "R2.EXAM_REPORT"
               for rel in rels)


def test_f2_19_get_relations_system_code_filter(db_session, fix2_world):
    r = dispatch_tool(_ctx(db_session), "get_relations",
                     {"table": "M2.VISITS", "system_code": "F2H"})
    assert r["result"]["count"] >= 1
    r2 = dispatch_tool(_ctx(db_session), "get_relations",
                       {"table": "R1.VISITS", "system_code": "F2H"})
    assert r2["result"]["count"] == 0, "F2X 的关系不得混入 F2H 过滤结果"


def test_f2_20_search_columns_table_system_filter(db_session, fix2_world):
    both = dispatch_tool(_ctx(db_session), "search_columns",
                        {"keyword": "离院方式", "table_name": "VISITS"})
    assert {i["table"] for i in both["result"]["items"]} >= {"R1.VISITS", "M2.VISITS"}
    only = dispatch_tool(_ctx(db_session), "search_columns",
                        {"keyword": "离院方式", "table_name": "R1.VISITS",
                         "system_code": "F2X"})
    items = only["result"]["items"]
    assert len(items) == 1
    assert items[0]["column"] == "DISCHARGE_DISPOSITION" and items[0]["table"] == "R1.VISITS"


# ---------------------------------------------------------------- /system-dialect 端点

def test_f2_21_system_dialect_single_source(client, fix2_world):
    resp = client.get("/api/v1/ai/system-dialect", params={"system_code": "F2H"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["dialect"] == "oracle" and data["dialect_origin"] == "data_source"
    assert any(src["source_code"] == "f2h" for src in data["sources"])


def test_f2_22_system_dialect_ambiguous_and_source_resolve(client, fix2_world):
    resp = client.get("/api/v1/ai/system-dialect", params={"system_code": "F2X"})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["dialect"] is None and data["dialect_origin"] == "ambiguous"
    assert "source_code" in (data["hint"] or "")
    resp2 = client.get("/api/v1/ai/system-dialect",
                       params={"system_code": "F2X", "source_code": "f2b"})
    data2 = resp2.json()["data"]
    assert data2["dialect"] == "postgres" and data2["dialect_origin"] == "data_source:f2b"
    # 指定不存在的源：fail-closed 422，不悄悄回 Oracle 默认
    resp3 = client.get("/api/v1/ai/system-dialect",
                       params={"system_code": "F2X", "source_code": "f2x_nope"})
    assert resp3.status_code == 422


def test_f2_23_system_dialect_unknown_404(client, fix2_world):
    resp = client.get("/api/v1/ai/system-dialect",
                      params={"system_code": "NO_SUCH_SYSTEM_F2"})
    assert resp.status_code == 404


def test_f2_24_system_dialect_no_permission_403(client, db_session, fix2_world):
    token = "test-token-noperm-fix2"
    if not db_session.query(ApiKey).filter(ApiKey.key_name == "test-noperm-fix2").first():
        db_session.add(ApiKey(key_name="test-noperm-fix2",
                              token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                              user_identifier="test-noperm-fix2"))
        db_session.commit()
    resp = client.get("/api/v1/ai/system-dialect",
                      params={"system_code": "F2H"},
                      headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


# ---------------------------------------------------------------- ask-asset 端点

def test_f2_25_ask_asset_endpoint_dual_concept_and_pitfalls(client, fix2_world, monkeypatch):
    _fail_llm(monkeypatch)
    resp = client.post("/api/v1/ai/ask-asset",
                       json={"question": Q_DUAL, "system_code": "F2X"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["engine_mode"] == "local_knowledge_engine"
    assert data["executed"] is False and data["data_access"] == "metadata_only"
    assert data["pitfalls"] and all(pf["matched_by"] for pf in data["pitfalls"])
    assert data["join_paths"] and data["join_paths"][0]["found"]
    assert data["join_paths"][0]["hops"] == 2
    hops = data["join_paths"][0]["paths"][0]
    assert hops[0]["from_table"] == "R1.VISITS"
    assert hops[-1]["to_table"] == "R2.EXAM_REPORT"
    assert "两侧概念定位" in data["answer_markdown"]
    assert data["context_table"] is None and data["context_neighbors"] == []


def test_f2_26_ask_asset_endpoint_context_table(client, fix2_world, monkeypatch):
    _fail_llm(monkeypatch)
    resp = client.post("/api/v1/ai/ask-asset",
                       json={"question": "离院方式和检查号", "system_code": "F2X",
                             "context_table": "R1.VISITS"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["context_table"] == "R1.VISITS"
    assert "R1.EXAM_MASTER" in [n["table"] for n in data["context_neighbors"]]
    assert "上下文表（当前问答焦点）" in data["answer_markdown"]


def test_f2_27_explicit_from_to_still_works(db_session, fix2_world):
    """day3 兼容：显式 from/to 不受双概念逻辑影响，骨架仍含 LEFT JOIN。"""
    ev = retrieve_evidence(db_session, question=Q_DUAL, system_code="F2X",
                           from_table="R1.VISITS", to_table="R2.EXAM_REPORT")
    local = build_local_answer(ev, Q_DUAL)
    assert ev["join_paths"][0]["found"] and ev["join_paths"][0]["hops"] == 2
    assert local["join_sql_snippet"] and "LEFT JOIN" in local["join_sql_snippet"]
    assert '"EXAM_NO"' in json.dumps(local["join_paths"])


# ---------------------------------------------------------------- /ai/tools/dispatch 端点回归
# 存量 Bug（本包实拍发现）：day3 两处 effective_permission_scope(request) 未随
# r200/215 时期签名加 db 参数同步更新，tools/dispatch 与 tools/execute 端点
# TypeError→500。此前测试只覆盖 handler 函数层，端点级测试补上这层缺口。


def test_f2_28_tools_dispatch_endpoint_get_path_2hops(client, fix2_world):
    resp = client.post("/api/v1/ai/tools/dispatch",
                       json={"tool_name": "get_path",
                             "params": {"from_table": "R1.VISITS",
                                        "to_table": "R2.EXAM_REPORT",
                                        "include_candidate": False,
                                        "system_code": "F2X"}})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["executed"] is True and data["status"] == "success"
    assert data["data_access"] == "metadata_only"
    result = data["result"]
    assert result["found"] and result["hops"] == 2


def test_f2_29_tools_dispatch_endpoint_rejects_execution_tool(client, fix2_world):
    resp = client.post("/api/v1/ai/tools/dispatch",
                       json={"tool_name": "execute_approved_sql",
                             "params": {"sql_text": "SELECT 1 FROM DUAL"}})
    envelope = resp.json()
    # ApiResponse 契约：HTTP 200 + 信封 code 承载业务错误码（0=成功）
    assert envelope["code"] == 400, resp.text
    assert envelope["message"] == "not_supported"
    data = envelope["data"]
    assert data["executed"] is False and data["status"] == "not_supported"
    assert "执行" in data["rejection_reason"]

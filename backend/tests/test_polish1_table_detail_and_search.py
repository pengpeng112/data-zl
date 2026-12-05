"""PKG-POLISH-1：表详情中文语义字段、结构化四元组关系匹配与中文字段搜索。

覆盖三类缺陷修复：
1. TableBrief/TableDetail Schema 丢 business_desc_cn/include_status/review_status、
   RelationOut 丢主键 id；
2. get_table / get_table_relations 只匹配满串 from_table/to_table（大小写敏感且忽略
   结构化 from/to_schema_name+table_name 端点列），且无同系统防串库校验；
3. /columns/search 与 /tables keyword 不搜中文字段（column_name_cn/business_desc_cn/
   value_desc_cn、table_name_cn）。
"""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.asset import AssetColumn, AssetRelation, AssetTable


def _ensure_polish1_table(db, schema: str, table: str, system: str = "HIS") -> AssetTable:
    row = db.scalar(
        select(AssetTable).where(AssetTable.schema_name == schema, AssetTable.table_name == table)
    )
    if not row:
        row = AssetTable(
            schema_name=schema,
            table_name=table,
            namespace_name=None,
            source_code="his_source_10_10_10_15",
            system_code=system,
            column_count=1,
            domain="test",
        )
        db.add(row)
    return row


# ──────────────────────────────────────────────
# 1. Schema 补字段：保存后回读不丢
# ──────────────────────────────────────────────


def test_table_detail_returns_business_desc_cn_after_save(client: TestClient, db_session) -> None:
    """表详情编辑保存 business_desc_cn 后，GET 详情必须原样带回（Schema 丢字段回归）。"""
    row = db_session.scalar(
        select(AssetTable).where(AssetTable.schema_name == "HIS", AssetTable.table_name == "PAT_VISIT")
    )
    resp = client.patch(
        f"/api/v1/tables/{row.id}/annotation",
        json={"business_desc_cn": "病案首页主表（POLISH1 回归）"},
    )
    assert resp.status_code == 200, resp.text

    detail = client.get("/api/v1/tables/HIS/PAT_VISIT").json()["data"]
    assert detail["business_desc_cn"] == "病案首页主表（POLISH1 回归）"


def test_table_detail_includes_include_status_and_review_status(client: TestClient, db_session) -> None:
    row = _ensure_polish1_table(db_session, "POLISH1", "STATUS_TBL")
    row.include_status = "included"
    row.review_status = "reviewed"
    db_session.commit()

    detail = client.get("/api/v1/tables/POLISH1/STATUS_TBL").json()["data"]
    assert detail["include_status"] == "included"
    assert detail["review_status"] == "reviewed"


def test_tables_list_items_carry_business_desc_cn(client: TestClient, db_session) -> None:
    """表清单 TableBrief 也必须带中文治理字段（同 Schema 补字段范围）。"""
    row = _ensure_polish1_table(db_session, "POLISH1", "BRIEF_TBL")
    row.business_desc_cn = "POLISH1 表清单回读校验"
    row.table_name_cn = "清单校验表"
    db_session.commit()

    items = client.get("/api/v1/tables?keyword=BRIEF_TBL").json()["data"]["items"]
    assert items, "keyword 命中至少 1 行"
    target = next(t for t in items if t["table_name"] == "BRIEF_TBL")
    assert target["business_desc_cn"] == "POLISH1 表清单回读校验"
    assert target["table_name_cn"] == "清单校验表"


def test_relation_out_includes_primary_key_id(client: TestClient) -> None:
    """新接入系统关系 rel_id 常为空；RelationOut 必须返回主键 id 供复核交互。"""
    rels = client.get("/api/v1/tables/HIS/PAT_VISIT/relations").json()["data"]
    assert rels, "种子关系命中 PAT_VISIT"
    assert all(r["id"] is not None for r in rels)
    # rel_id 允许为空但字段本身存在（OpenAPI 契约兼容）
    assert "rel_id" in rels[0]


# ──────────────────────────────────────────────
# 2. 结构化四元组关系匹配（get_table / get_table_relations / 邻居图）
# ──────────────────────────────────────────────


def _add_structured_relation(db, **overrides) -> AssetRelation:
    """结构化端点关系：from_table/to_table 满串故意留空/写裸表名，只回填四元组列。"""
    rel = AssetRelation(
        domain="test",
        from_table=overrides.get("from_table"),
        from_columns="K1",
        to_table=overrides.get("to_table"),
        to_columns="K1",
        join_condition="POLISH1.CORE_TBL.K1 = POLISH1.DIM_TBL.K1",
        cardinality="N:1",
        confidence="A",
        validation_status="verified",
        from_system_code=overrides.get("from_system_code", "HIS"),
        from_source_code=overrides.get("from_source_code", "his_source_10_10_10_15"),
        from_schema_name=overrides.get("from_schema_name", "POLISH1"),
        from_table_name=overrides.get("from_table_name", "CORE_TBL"),
        to_system_code=overrides.get("to_system_code", "HIS"),
        to_source_code=overrides.get("to_source_code", "his_source_10_10_10_15"),
        to_schema_name=overrides.get("to_schema_name", "POLISH1"),
        to_table_name=overrides.get("to_table_name", "DIM_TBL"),
    )
    db.add(rel)
    db.commit()
    return rel


def test_relation_quadruple_from_endpoint_counted(client: TestClient, db_session) -> None:
    """结构化四元组 from 端点（from_table 为空）必须计入 relation_count 并出现在关系列表。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    _add_structured_relation(db_session)

    detail = client.get("/api/v1/tables/POLISH1/CORE_TBL").json()["data"]
    assert detail["relation_count"] >= 1, "结构化 from 端点不能误算为 0"

    rels = client.get("/api/v1/tables/POLISH1/CORE_TBL/relations").json()["data"]
    assert any(r["from_table_name"] == "CORE_TBL" for r in rels)


def test_relation_quadruple_to_endpoint_counted(client: TestClient, db_session) -> None:
    """结构化四元组 to 端点同样命中（对称校验）。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    _add_structured_relation(db_session)

    detail = client.get("/api/v1/tables/POLISH1/DIM_TBL").json()["data"]
    assert detail["relation_count"] >= 1, "结构化 to 端点不能误算为 0"

    rels = client.get("/api/v1/tables/POLISH1/DIM_TBL/relations").json()["data"]
    assert any(r["to_table_name"] == "DIM_TBL" for r in rels)


def test_relation_full_name_case_insensitive(client: TestClient, db_session) -> None:
    """旧式满串端点大小写不一致（his.pat_visit 小写）也必须命中。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    _add_structured_relation(db_session, from_table="polish1.core_tbl", from_table_name=None, from_schema_name=None)

    detail = client.get("/api/v1/tables/POLISH1/CORE_TBL").json()["data"]
    assert detail["relation_count"] >= 1, "小写满串端点不能漏配"


def test_bare_table_name_with_schema_quadruple_matched(client: TestClient, db_session) -> None:
    """from_table 只写裸表名 + 结构化 schema 列补全身份的组合命中。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    rel = _add_structured_relation(db_session)
    rel.from_table = "CORE_TBL"  # 裸表名（无 schema 前缀）
    db_session.commit()

    detail = client.get("/api/v1/tables/POLISH1/CORE_TBL").json()["data"]
    assert detail["relation_count"] >= 1, "裸表名+schema 四元组不能漏配"


def test_cross_system_same_name_table_excluded(client: TestClient, db_session) -> None:
    """异系统同名表的关系不得串入当前表（端点带 from_system_code 且不同→排除）。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    _add_structured_relation(db_session, from_system_code="OTHER_SYS", from_source_code="other_src")

    detail = client.get("/api/v1/tables/POLISH1/CORE_TBL").json()["data"]
    rels = client.get("/api/v1/tables/POLISH1/CORE_TBL/relations").json()["data"]
    # 该关系 from 端点系统不符被排除；但 to 端点（DIM_TBL，系统 HIS）命中同一条关系？
    # 匹配语义按端点判定：from 端点命中但系统不符→不可经 from 命中；to 端点是 DIM_TBL。
    # 因此对 CORE_TBL（from 端点系统不符）必须 0 命中，对 DIM_TBL 仍 1 命中。
    assert detail["relation_count"] == 0, "异系统同名表关系不得串入 CORE_TBL"
    dim_detail = client.get("/api/v1/tables/POLISH1/DIM_TBL").json()["data"]
    assert dim_detail["relation_count"] == 1, "DIM_TBL 经合法 to 端点仍应命中"
    assert rels == []


def test_same_system_relation_included(client: TestClient, db_session) -> None:
    """端点系统编码一致（大小写不同）→ 正常命中。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    _add_structured_relation(db_session, from_system_code="his", from_source_code="his_source_10_10_10_15")

    detail = client.get("/api/v1/tables/POLISH1/CORE_TBL").json()["data"]
    assert detail["relation_count"] == 1


def test_legacy_relation_without_system_codes_still_matched(client: TestClient, db_session) -> None:
    """端点未携带系统编码的旧关系保持兼容（不排除）。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    _add_structured_relation(
        db_session,
        from_system_code=None,
        from_source_code=None,
        to_system_code=None,
        to_source_code=None,
    )

    detail = client.get("/api/v1/tables/POLISH1/CORE_TBL").json()["data"]
    assert detail["relation_count"] == 1


def test_neighbor_graph_with_structured_relation(client: TestClient, db_session) -> None:
    """graph/neighbors 对结构化四元组关系返回非空图（表详情页关系拓扑数据源）。"""
    _ensure_polish1_table(db_session, "POLISH1", "CORE_TBL")
    _ensure_polish1_table(db_session, "POLISH1", "DIM_TBL")
    _add_structured_relation(db_session)

    resp = client.get("/api/v1/graph/neighbors", params={"table": "POLISH1.CORE_TBL", "depth": 1})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert len(data["nodes"]) > 0
    assert len(data["edges"]) > 0
    assert any(
        "DIM_TBL" in (n.get("label") or "") or n.get("table_name") == "DIM_TBL"
        for n in data["nodes"]
    )


# ──────────────────────────────────────────────
# 3. 中文字段/表名搜索
# ──────────────────────────────────────────────


def _ensure_column(db, schema, table, column, name_cn=None, business=None, value=None) -> None:
    row = db.scalar(
        select(AssetColumn).where(
            AssetColumn.schema_name == schema,
            AssetColumn.table_name == table,
            AssetColumn.column_name == column,
        )
    )
    if not row:
        row = AssetColumn(
            system_code="HIS",
            source_code="his_source_10_10_10_15",
            namespace_name=None,
            schema_name=schema,
            table_name=table,
            column_id=90,
            column_name=column,
            data_type="VARCHAR2",
            nullable="Y",
        )
        db.add(row)
    row.column_name_cn = name_cn
    row.business_desc_cn = business
    row.value_desc_cn = value
    db.commit()


def test_columns_search_hits_column_name_cn(client: TestClient, db_session) -> None:
    _ensure_polish1_table(db_session, "POLISH1", "CN_TBL")
    _ensure_column(db_session, "POLISH1", "CN_TBL", "MR_NO", name_cn="病案编号")

    resp = client.get("/api/v1/columns/search", params={"keyword": "病案编号"}).json()["data"]
    assert resp["total"] >= 1
    assert any(c["column_name"] == "MR_NO" for c in resp["items"])


def test_columns_search_hits_business_desc_cn(client: TestClient, db_session) -> None:
    _ensure_polish1_table(db_session, "POLISH1", "CN_TBL")
    _ensure_column(db_session, "POLISH1", "CN_TBL", "DEATH_FLAG", business="死亡标志（POLISH1）")

    resp = client.get("/api/v1/columns/search", params={"keyword": "死亡标志"}).json()["data"]
    assert any(c["column_name"] == "DEATH_FLAG" for c in resp["items"])


def test_columns_search_hits_value_desc_cn(client: TestClient, db_session) -> None:
    _ensure_polish1_table(db_session, "POLISH1", "CN_TBL")
    _ensure_column(db_session, "POLISH1", "CN_TBL", "SEX_CODE", value="1 男 / 2 女 / 9 未知")

    resp = client.get("/api/v1/columns/search", params={"keyword": "未知"}).json()["data"]
    assert any(c["column_name"] == "SEX_CODE" for c in resp["items"])


def test_columns_search_filters_system_schema_table(client: TestClient, db_session) -> None:
    _ensure_polish1_table(db_session, "POLISH1", "CN_TBL")
    _ensure_column(db_session, "POLISH1", "CN_TBL", "MR_NO", name_cn="病案编号")
    # 同名中文列放入另一 schema，验证过滤参数收窄
    _ensure_polish1_table(db_session, "POLISH1", "CN_TBL2")
    _ensure_column(db_session, "POLISH1", "CN_TBL2", "MR_NO2", name_cn="病案编号")

    resp = client.get(
        "/api/v1/columns/search",
        params={"keyword": "病案编号", "schema_name": "POLISH1", "table_name": "CN_TBL"},
    ).json()["data"]
    assert resp["total"] >= 1
    assert all(c["table_name"] == "CN_TBL" for c in resp["items"])


def test_tables_keyword_searches_chinese_name_and_desc(client: TestClient, db_session) -> None:
    row = _ensure_polish1_table(db_session, "POLISH1", "CN_TABLE")
    row.table_name_cn = "病案首页"
    row.business_desc_cn = "住院病案首页主表"
    db_session.commit()

    by_cn = client.get("/api/v1/tables", params={"keyword": "病案首页"}).json()["data"]
    assert any(t["table_name"] == "CN_TABLE" for t in by_cn["items"])

    by_desc = client.get("/api/v1/tables", params={"keyword": "住院病案首页主表"}).json()["data"]
    assert any(t["table_name"] == "CN_TABLE" for t in by_desc["items"])

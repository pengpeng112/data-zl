# -*- coding: utf-8 -*-
"""r220: 新输血系统（TRANSFUSION_NEW / 10.10.8.7 XH_BIS_4.0 / SQL Server 2012）
元数据与关系入库平台（容器内执行，读 /tmp/xh40_metadata.json）。

授权：用户 2026-10-28 提供 sa/Xiheng_user 凭据并要求"只读探索表结构和数据关系，加入到数据资产系统"。
动作：
  1) asset_tables 92 行（76 表+16 视图）+ asset_columns 2041 行
  2) asset_relations 24 条（A=视图在用+核验1.0；B=数据核验≥0.99；C=结构推断）
     XH_BIS_4.0 含点号，populate_endpoint_fields 拆分失配 → 端点五元组手工绑定
  3) GovernAuditLog 审计 + 回读验证。幂等：非空即中止。"""
import json

from sqlalchemy import select, text

from app.core.db import SessionLocal
from app.models.asset import AssetColumn, AssetRelation, AssetTable
from app.models.governance_base import GovernAuditLog
from app.services.relation_identity import populate_endpoint_fields

SYS = "TRANSFUSION_NEW"
SRC = "bloodnew_sqlserver_10_10_8_7"
SCHEMA = "XH_BIS_4.0.dbo"
NS = "XH_BIS_4.0"
OPERATOR = "onboard-bloodnew-20261028"

meta = json.load(open("/tmp/xh40_metadata.json", encoding="utf-8"))

db = SessionLocal()
report = {}
try:
    existing_t = db.scalar(text(f"select count(*) from asset.asset_tables where system_code='{SYS}'"))
    existing_c = db.scalar(text(f"select count(*) from asset.asset_columns where system_code='{SYS}'"))
    existing_r = db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}'"))
    if existing_t or existing_c or existing_r:
        raise SystemExit(f"非空系统（tables={existing_t}, cols={existing_c}, rels={existing_r}），中止防重导")

    cols_by_table = {}
    for c in meta["columns"]:
        cols_by_table.setdefault(c["tname"], []).append(c)

    n_tables = 0
    for t in meta["tables"]:
        db.add(AssetTable(
            system_code=SYS, source_code=SRC,
            schema_name=SCHEMA, table_name=t["tname"],
            table_name_cn=t["cn"] or t["tcomment"] or None,
            name_cn_source="sys_tableinfo/extended_property" if (t["cn"] or t["tcomment"]) else None,
            comment=t["tcomment"] or t["cn"] or None,
            table_role="view" if t["ttype"] == "V" else None,
            row_count_stats=str(t["trows"]) if t["trows"] is not None else None,
            column_count=len(cols_by_table.get(t["tname"], [])),
            include_status="keep",
            note=t["note"],
            source="r220-bloodnew-20261028 sys.* 只读采集",
        ))
        n_tables += 1

    SENSITIVE = {"userpwd", "idnum", "tel", "phoneno", "mobile", "address", "selfidnum",
                 "donationidnum", "phonenumber", "patient_name", "patname", "name"}
    SENSITIVE_TABLES = {"Sys_User", "Sys_User0701", "Bld_Donation", "Lis_List", "Lis_Result"}
    n_cols = 0
    for tname, cols in cols_by_table.items():
        for c in cols:
            cname_l = c["cname"].lower()
            db.add(AssetColumn(
                system_code=SYS, source_code=SRC,
                schema_name=SCHEMA, table_name=tname,
                column_id=c["pos"], column_name=c["cname"],
                column_name_cn=c["cn"] or c["ccomment"] or None,
                name_cn_source="sys_tablecolumn/extended_property" if (c["cn"] or c["ccomment"]) else None,
                data_type=c["dtype"], length=c["mlen"], nullable=c["nullable"],
                comment=c["ccomment"] or c["cn"] or None,
                is_sensitive=(cname_l in SENSITIVE
                              or (cname_l in ("name",) and tname in ("Doc_ApplySheet", "Yy_MedRecords", "Nur_BloodTakeSheet", "Xk_UnusualReaction"))),
            ))
            n_cols += 1
    db.flush()
    report = {"tables": n_tables, "columns": n_cols}
    print("[import]", json.dumps(report, ensure_ascii=False))
    db.commit()
except SystemExit:
    db.close()
    raise

# ---------- relations ----------
max_rel = db.scalar(text("select coalesce(max(rel_id), 0) from asset.asset_relations"))
n_rel = 0
skipped = 0
for i, r in enumerate(meta["relations"]):
    v = meta["verification"].get(r["metrics_key"]) or {}
    metrics = f"distinct_vals={v.get('distinct_vals')}, matched={v.get('matched')}, rate={v.get('rate')}" if v else "structural"
    rel = AssetRelation(
        rel_id=max_rel + 1 + i, domain=SYS,
        from_table=r["from_table"], from_columns=r["from_columns"],
        to_table=r["to_table"], to_columns=r["to_columns"],
        join_condition=r["join_condition"],
        confidence=r["confidence"], validation_status=r["validation_status"],
        validation_metrics=metrics, note=r["note"],
    )
    populate_endpoint_fields(db, rel)
    # XH_BIS_4.0 库名含点，限定名拆分失配：端点五元组手工绑定本系统
    rel.from_namespace_name = NS
    rel.from_schema_name = "dbo"
    rel.from_table_name = r["from_table"].rsplit(".", 1)[-1]
    rel.from_system_code = SYS
    rel.from_source_code = SRC
    rel.to_namespace_name = NS
    rel.to_schema_name = "dbo"
    rel.to_table_name = r["to_table"].rsplit(".", 1)[-1]
    rel.to_system_code = SYS
    rel.to_source_code = SRC
    if db.scalar(select(AssetRelation.id).where(
            AssetRelation.relation_business_key == rel.relation_business_key)):
        skipped += 1
        continue
    db.add(rel)
    n_rel += 1
db.flush()

db.add(GovernAuditLog(
    module="tables", entity_type="asset_tables+asset_columns+asset_relations",
    entity_ref=SYS, action="import_metadata_and_relations", operator=OPERATOR,
    reason="用户提供新输血系统 SQL Server（10.10.8.7 XH_BIS_4.0，sa/Xiheng_user）并授权只读探索后写入资产系统（对话 2026-10-28）；同日凭据登记 bloodnew_sqlserver_10_10_8_7.readonly（sa，旧件备份 .bak-20261028）、数据源 database_name 由三库串修正为 XH_BIS_4.0",
    after_data={"system": SYS, "source": SRC, "tables": report["tables"],
                "columns": report["columns"], "relations": n_rel,
                "verified_pairs": len(meta["verification"])}))
db.commit()

rb = {
    "tables": db.scalar(text(f"select count(*) from asset.asset_tables where system_code='{SYS}'")),
    "columns": db.scalar(text(f"select count(*) from asset.asset_columns where system_code='{SYS}'")),
    "relations": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}'")),
    "formal": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}' and relation_layer='formal'")),
    "candidate": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}' and relation_layer='candidate'")),
    "unresolved_endpoints": db.scalar(text(f"select count(*) from asset.asset_relations where domain='{SYS}' and (from_system_code is null or to_system_code is null)")),
}
print("[readback]", json.dumps(rb, ensure_ascii=False))
print("[relations]", json.dumps({"inserted": n_rel, "skipped_dup": skipped}, ensure_ascii=False))
db.close()

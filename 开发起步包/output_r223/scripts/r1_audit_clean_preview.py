# -*- coding: utf-8 -*-
"""223-R1 S1.2 只读预览：脏表/脏值域/伪缺陷/NULL 端点关系精确影响核查。

只读：会话首条语句 SET TRANSACTION READ ONLY；零写入。输出 JSON 至 out-dir。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402

_ap = argparse.ArgumentParser(description="223-R1 只读预览")
_ap.add_argument("--in-dir", default="/tmp/r223/in")
_ap.add_argument("--out-dir", default="/tmp/r223/out")
_args = _ap.parse_args()
OUT = Path(_args.out_dir)
OUT.mkdir(parents=True, exist_ok=True)

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
out = {"generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds")}

# ---- 1) 脏表 id=33715（Q2 已批 HIS/AnyImage.dbo/FXJCPT_ESB_BS25016，保护 id=6330）----
out["t33715_table_row"] = [dict(r._mapping) for r in db.execute(text(
    "SELECT id, system_code, source_code, schema_name, table_name, column_count "
    "FROM asset.asset_tables WHERE id = 33715"))]
out["t33715_cols_exact"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_columns WHERE system_code='HIS' "
    "AND source_code='his_source_10_10_10_15' AND schema_name='AnyImage.dbo' "
    "AND table_name='FXJCPT_ESB_BS25016'")).scalar()
out["t33715_multi_where_table"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_tables WHERE id=33715 AND system_code='HIS' "
    "AND source_code='his_source_10_10_10_15' AND schema_name='AnyImage.dbo' "
    "AND table_name='FXJCPT_ESB_BS25016'")).scalar()
out["t33715_refs"] = {
    "relations": db.execute(text(
        "SELECT count(*) FROM asset.asset_relations WHERE from_system_code='HIS' "
        "AND from_source_code='his_source_10_10_10_15' AND from_schema_name='AnyImage.dbo' "
        "AND from_table_name='FXJCPT_ESB_BS25016'")).scalar()
        + db.execute(text(
        "SELECT count(*) FROM asset.asset_relations WHERE to_system_code='HIS' "
        "AND to_source_code='his_source_10_10_10_15' AND to_schema_name='AnyImage.dbo' "
        "AND to_table_name='FXJCPT_ESB_BS25016'")).scalar(),
    "reviews": db.execute(text(
        "SELECT count(*) FROM asset.asset_relation_reviews WHERE from_system_code='HIS' "
        "AND from_source_code='his_source_10_10_10_15' AND from_table='FXJCPT_ESB_BS25016'")).scalar()
        + db.execute(text(
        "SELECT count(*) FROM asset.asset_relation_reviews WHERE to_system_code='HIS' "
        "AND to_source_code='his_source_10_10_10_15' AND to_table='FXJCPT_ESB_BS25016'")).scalar(),
    "vds": db.execute(text(
        "SELECT count(*) FROM asset.asset_column_value_domains WHERE system_code='HIS' "
        "AND source_code='his_source_10_10_10_15' AND schema_name='AnyImage.dbo' "
        "AND table_name='FXJCPT_ESB_BS25016'")).scalar(),
}
# 分类行：object_ref / object_physical_key 含该表名的全部行，按精确/尾空格分桶
cls_rows = [dict(r._mapping) for r in db.execute(text(
    "SELECT id, object_type, object_ref, object_physical_key, object_id, status "
    "FROM asset.asset_ds_classifications "
    "WHERE object_ref LIKE '%FXJCPT_ESB_BS25016%' OR object_physical_key::text LIKE '%FXJCPT_ESB_BS25016%' "
    "ORDER BY id"))]
for r in cls_rows:
    r["ref_exact_his_nospace"] = bool(
        r["object_ref"] and "HIS" in str(r["object_ref"])
        and str(r["object_ref"]).rstrip() == str(r["object_ref"]).replace("FXJCPT_ESB_BS25016 ", "FXJCPT_ESB_BS25016"))
out["t33715_classifications_all"] = cls_rows
out["t33715_cls_count"] = len(cls_rows)
# 保护对象 id=6330（ULTRASOUND_ENDOSCOPY 带尾空格表）
out["t6330_table_row"] = [dict(r._mapping) for r in db.execute(text(
    "SELECT id, system_code, source_code, schema_name, table_name, column_count "
    "FROM asset.asset_tables WHERE id=6330"))]
out["t6330_cols"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_columns WHERE table_name='FXJCPT_ESB_BS25016 '")).scalar()
out["t6330_cls"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_ds_classifications WHERE object_ref LIKE '%FXJCPT_ESB_BS25016 %' "
    "OR object_physical_key::text LIKE '%FXJCPT_ESB_BS25016 %'")).scalar()

# ---- 2) 脏值域 id=2998（PACS_SOURCE）与其余超长/JSON 码值扫描 ----
out["vd2998_main"] = [dict(r._mapping) for r in db.execute(text(
    "SELECT id, system_code, source_code, schema_name, table_name, column_name, code, status "
    "FROM asset.asset_column_value_domains WHERE id=2998"))]
out["vd2998_evidences"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_column_value_domain_evidences WHERE domain_id=2998")).scalar()
scan = [dict(r._mapping) for r in db.execute(text(
    "SELECT id, system_code, source_code, table_name, column_name, code, status, length(code) AS code_len "
    "FROM asset.asset_column_value_domains "
    "WHERE length(code) > 40 OR code LIKE '{%' OR code LIKE '[%' ORDER BY id LIMIT 200"))]
out["vd_bad_scan_count_all"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_column_value_domains "
    "WHERE length(code) > 40 OR code LIKE '{%' OR code LIKE '[%'")).scalar()
out["vd_bad_scan_sample"] = scan

# ---- 3) DW.SHEETS 伪缺陷核对（平台列数 vs columns.csv 含 3 空格名列）----
out["dw_sheets_platform"] = [dict(r._mapping) for r in db.execute(text(
    "SELECT t.id, t.system_code, t.source_code, t.schema_name, t.table_name, t.column_count, "
    "(SELECT count(*) FROM asset.asset_columns c WHERE c.system_code=t.system_code "
    " AND c.source_code=t.source_code AND c.schema_name=t.schema_name AND c.table_name=t.table_name) AS actual_cols "
    "FROM asset.asset_tables t WHERE t.schema_name='dw' AND lower(t.table_name)='sheets'"))]

# ---- 4) 15 条 NULL 端点关系现状 ----
out["null15"] = [dict(r._mapping) for r in db.execute(text(
    "SELECT id, domain, from_system_code, from_source_code, from_table_name, "
    "to_system_code, to_source_code, to_table_name "
    "FROM asset.asset_relations WHERE id IN (91,487,488,489,490,491,503,504,505,506,507,508,509,510,511) "
    "ORDER BY id"))]
out["null_endpoint_total"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_relations "
    "WHERE (from_system_code IS NULL OR to_system_code IS NULL)")).scalar()

# ---- 5) 写前基线（供 apply 断言与二次干跑对照）----
out["baseline"] = {
    "tables_total": db.execute(text("SELECT count(*) FROM asset.asset_tables")).scalar(),
    "columns_total": db.execute(text("SELECT count(*) FROM asset.asset_columns")).scalar(),
    "relations_total": db.execute(text("SELECT count(*) FROM asset.asset_relations")).scalar(),
    "vd_total": db.execute(text("SELECT count(*) FROM asset.asset_column_value_domains")).scalar(),
    "vd_ev_total": db.execute(text("SELECT count(*) FROM asset.asset_column_value_domain_evidences")).scalar(),
    "cls_total": db.execute(text("SELECT count(*) FROM asset.asset_ds_classifications")).scalar(),
}
# column_count 四键漂移精确数（写前）
out["colcnt_drift_before"] = db.execute(text(
    """
    WITH actual AS (
      SELECT COALESCE(system_code,'') AS sysc, COALESCE(source_code,'') AS srcc,
             schema_name, table_name, COUNT(*)::int AS cnt
      FROM asset.asset_columns GROUP BY 1,2,3,4
    )
    SELECT count(*) FROM asset.asset_tables t
    LEFT JOIN actual a
      ON a.sysc = COALESCE(t.system_code,'') AND a.srcc = COALESCE(t.source_code,'')
     AND a.schema_name = t.schema_name AND a.table_name = t.table_name
    WHERE COALESCE(t.column_count, -1) <> COALESCE(a.cnt, 0)
    """)).scalar()

db.close()
(OUT / "r1_preview.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("t33715: table_row=%s cols_exact=%s cls=%s refs=%s" % (
    bool(out["t33715_table_row"]), out["t33715_cols_exact"], out["t33715_cls_count"], out["t33715_refs"]))
print("t6330: cols=%s cls=%s table=%s" % (out["t6330_cols"], out["t6330_cls"],
      out["t6330_table_row"][0]["column_count"] if out["t6330_table_row"] else None))
print("vd2998: main=%s evidences=%s" % (len(out["vd2998_main"]), out["vd2998_evidences"]))
print("vd_bad_scan: total=%s sample=%s" % (out["vd_bad_scan_count_all"], len(out["vd_bad_scan_sample"])))
print("dw_sheets:", out["dw_sheets_platform"])
print("null15 ids:", [r["id"] for r in out["null15"]], "null_endpoint_total=", out["null_endpoint_total"])
print("baseline:", json.dumps(out["baseline"], ensure_ascii=False))
print("colcnt_drift_before:", out["colcnt_drift_before"])

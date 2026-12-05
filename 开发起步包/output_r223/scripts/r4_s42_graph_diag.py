# -*- coding: utf-8 -*-
"""223-R4 S4.2 图谱诊断全量明细只读导出（容器内执行；与 /api/v1/graph/diagnostics 同款 + 明细清单）。

产出 --out-dir/graph_diag_raw.json：
  endpoint   直接调用 graph.diagnostics(db)（同款口径的总数）
  details    orphan_references / duplicate_business_keys / same_endpoint_multi_edges /
             missing_physical_endpoints 的逐条明细（含引用计数）
"""
import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.api.v1.graph import diagnostics  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402

_ap = argparse.ArgumentParser()
_ap.add_argument("--out-dir", default="/tmp/r224/r4/out")
A = _ap.parse_args()
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
out = {"generated_at": datetime.now(UTC).isoformat(), "read_only": True}

resp = diagnostics(db=db)
out["endpoint"] = resp.data

out["details"] = {}
# 孤儿引用明细（与端点同口径：端点名不在 asset_tables 的 schema.table 集合，[VIEW] 前缀除外）
out["details"]["orphan_references"] = [dict(r) for r in db.execute(text("""
    WITH names AS (
        SELECT from_table AS t FROM asset.asset_relations
        UNION ALL SELECT to_table FROM asset.asset_relations),
    known AS (
        SELECT schema_name || '.' || table_name AS k FROM asset.asset_tables
        WHERE schema_name IS NOT NULL AND table_name IS NOT NULL)
    SELECT n.t, count(*) AS refs
    FROM names n
    WHERE n.t IS NOT NULL AND n.t NOT LIKE '[VIEW] %' AND n.t NOT IN (SELECT k FROM known)
    GROUP BY n.t ORDER BY refs DESC, n.t""")).mappings()]
# 稳定业务键重复明细
out["details"]["duplicate_business_keys"] = [dict(r) for r in db.execute(text("""
    SELECT relation_business_key AS k, count(*) AS cnt,
           string_agg(id::text, ',' ORDER BY id) AS ids,
           min(from_table || ' -> ' || to_table) AS sample
    FROM asset.asset_relations
    WHERE relation_business_key IS NOT NULL
    GROUP BY relation_business_key HAVING count(*) > 1
    ORDER BY cnt DESC, k""")).mappings()]
# 同端点多边（信息项）
out["details"]["same_endpoint_multi_edges"] = [dict(r) for r in db.execute(text("""
    SELECT from_table || ' -> ' || to_table AS pair, count(*) AS cnt,
           string_agg(id::text, ',' ORDER BY id) AS ids
    FROM asset.asset_relations
    GROUP BY from_table, to_table HAVING count(*) > 1
    ORDER BY cnt DESC, pair""")).mappings()]
# 缺物理端点明细
out["details"]["missing_physical_endpoints"] = [dict(r) for r in db.execute(text("""
    SELECT id, from_table, to_table,
           (from_system_code IS NULL) AS f_sys, (from_source_code IS NULL) AS f_src,
           (from_schema_name IS NULL) AS f_sch, (from_table_name IS NULL) AS f_tab,
           (to_system_code IS NULL) AS t_sys, (to_source_code IS NULL) AS t_src,
           (to_schema_name IS NULL) AS t_sch, (to_table_name IS NULL) AS t_tab
    FROM asset.asset_relations
    WHERE from_system_code IS NULL OR from_source_code IS NULL OR from_schema_name IS NULL
       OR from_table_name IS NULL OR to_system_code IS NULL OR to_source_code IS NULL
       OR to_schema_name IS NULL OR to_table_name IS NULL
    ORDER BY id""")).mappings()]
db.rollback()

(OUT / "graph_diag_raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
ep = out["endpoint"]
print(json.dumps({k: ep[k] for k in ("table_count", "relation_count", "missing_physical_endpoints",
                                     "unresolved_endpoints", "duplicate_business_keys",
                                     "same_endpoint_multi_edges", "orphan_references")}, ensure_ascii=False))
print("[DETAIL] orphans=%d dupkeys=%d multiedge=%d missing=%d" % (
    len(out["details"]["orphan_references"]), len(out["details"]["duplicate_business_keys"]),
    len(out["details"]["same_endpoint_multi_edges"]), len(out["details"]["missing_physical_endpoints"])))
print("[DONE] -> %s/graph_diag_raw.json" % OUT)

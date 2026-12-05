# -*- coding: utf-8 -*-
"""223-R3 S3.1 关系快照只读导出（容器内执行；仅 SELECT，不写库）。

按 223 §3 S3.1：基于 R1 回灌后的最新平台状态，重导 t5 所需的两份关系原始快照到 --out-dir：
  raw_relation_reviews.json / raw_formal_relations.json
SQL 与 output_r222/scripts/t1_platform_audit.py 第 7b 节逐字一致（另两份 platform_keys.json /
platform_pk_types.json 直接复用 r222 的 t1b_dump_keys.py / t5b_dump_pk_types.py 原脚本导出）。
"""
import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import engine  # noqa: E402

_ap = argparse.ArgumentParser(description="223-R3 S3.1 关系快照导出")
_ap.add_argument("--out-dir", default="/tmp/r223/r3/out")
A = _ap.parse_args()
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)


def q_ro(sql):
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        return [dict(r) for r in conn.execute(text(sql)).mappings().all()]


def dump_json(name, obj):
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


started = datetime.now(UTC).isoformat()
reviews = q_ro("""
    SELECT id, relation_scope, source_relation_id, from_system_code, from_source_code,
           from_table, from_columns, to_system_code, to_source_code, to_table, to_columns,
           join_condition, relation_desc_cn, confidence, validation_status, review_status,
           reviewer, reviewed_at, review_note, source_evidence
    FROM asset.asset_relation_reviews ORDER BY id""")
dump_json("raw_relation_reviews.json", {"generated_at": started, "total": len(reviews), "reviews": reviews})
formals = q_ro("""
    SELECT id, relation_business_key, domain, from_system_code, from_source_code,
           from_schema_name, from_table_name, from_columns,
           to_system_code, to_source_code, to_schema_name, to_table_name, to_columns,
           join_condition, cardinality, relation_layer, validation_status
    FROM asset.asset_relations ORDER BY id""")
dump_json("raw_formal_relations.json", {"generated_at": started, "total": len(formals), "relations": formals})
print("[DONE] reviews=%d formals=%d -> %s" % (len(reviews), len(formals), OUT))

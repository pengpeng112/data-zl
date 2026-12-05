# -*- coding: utf-8 -*-
"""阶段5-1：生产平台元数据导出（只读，REPEATABLE READ READ ONLY）。
输出 /tmp/s10_export/tables.csv 与 columns.csv（含显式 namespace 与 source 列）。"""
import csv
import json
import os
from sqlalchemy import create_engine, text
from app.core.config import settings

OUT = "/tmp/s10_export"
os.makedirs(OUT, exist_ok=True)

eng = create_engine(str(settings.db_url), connect_args={"connect_timeout": 8})

TABLE_HEADER = ["schema", "table", "comment", "row_count_stats", "column_count",
                "domain", "grain", "pk", "confidence", "note", "source", "namespace"]
COLUMN_HEADER = ["schema", "table", "column_id", "column", "data_type", "length",
                 "nullable", "comment", "source", "namespace"]

meta = {}
with eng.connect() as c:
    c.execute(text("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
    c.execute(text("SET SESSION default_transaction_read_only = on"))
    c.execute(text("SET statement_timeout = 60000"))
    c.execute(text("COMMIT"))

    n_t = 0
    with open(f"{OUT}/tables.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(TABLE_HEADER)
        for r in c.execute(text(
                "select coalesce(namespace_name,''), coalesce(schema_name,''), table_name, "
                "coalesce(comment,''), coalesce(row_count_stats,''), coalesce(column_count,0), "
                "coalesce(domain,''), coalesce(grain,''), coalesce(pk,''), coalesce(confidence,''), "
                "coalesce(note,''), coalesce(source_code,'') "
                "from asset.asset_tables order by id")):
            ns, schema, table = r[0], r[1], r[2]
            w.writerow([schema if not ns else schema, table, r[3], r[4], r[5], r[6], r[7],
                        r[8], r[9], r[10], r[11], ns])
            n_t += 1

    n_c = 0
    with open(f"{OUT}/columns.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMN_HEADER)
        for r in c.execute(text(
                "select coalesce(namespace_name,''), coalesce(schema_name,''), table_name, "
                "coalesce(column_id,0), column_name, coalesce(data_type,''), coalesce(length::text,''), "
                "coalesce(nullable,''), coalesce(comment,''), coalesce(source_code,'') "
                "from asset.asset_columns order by id")):
            ns, schema, table = r[0], r[1], r[2]
            w.writerow([schema, table, r[3], r[4], r[5], r[6], r[7], r[8], r[9], ns])
            n_c += 1

    c.execute(text("ROLLBACK"))

meta = {"tables_rows": n_t, "columns_rows": n_c,
        "tables_bytes": os.path.getsize(f"{OUT}/tables.csv"),
        "columns_bytes": os.path.getsize(f"{OUT}/columns.csv")}
print(json.dumps(meta, ensure_ascii=False))

# -*- coding: utf-8 -*-
"""r216: 平台生产全量导出三段 CSV（tables/columns/relationships）到 /tmp，
供本地资产包刷新（只读，171 B 段口径的列选择）。"""
import csv

from sqlalchemy import text

from app.core.db import SessionLocal

db = SessionLocal()

with open("/tmp/pkg_tables.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["schema", "table", "comment", "row_count_stats", "column_count",
                "domain", "grain", "pk", "confidence", "note", "system_code", "source_code"])
    for row in db.execute(text(
            """select coalesce(schema_name,''), table_name, coalesce(comment,''), coalesce(row_count_stats,''),
               coalesce(column_count,0), coalesce(domain,''), coalesce(grain,''), coalesce(pk,''),
               coalesce(confidence,''), coalesce(note,''), system_code, coalesce(source_code,'')
               from asset.asset_tables order by schema_name, table_name""")):
        w.writerow(row)

with open("/tmp/pkg_columns.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["schema", "table", "column_id", "column", "data_type", "length", "nullable", "comment"])
    for row in db.execute(text(
            """select coalesce(schema_name,''), table_name, coalesce(column_id::text,''), column_name,
               coalesce(data_type,''), coalesce(length::text,''), coalesce(nullable::text,''), coalesce(comment,'')
               from asset.asset_columns order by schema_name, table_name, column_id nulls last, column_name""")):
        w.writerow(row)

with open("/tmp/pkg_relations.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "domain", "from_table", "from_columns", "to_table", "to_columns",
                "join_condition", "cardinality", "confidence", "validation_level",
                "validation_status", "validation_metrics", "note", "validation_note"])
    for row in db.execute(text(
            """select id, coalesce(domain,''), from_table, coalesce(from_columns,''), to_table,
               coalesce(to_columns,''), coalesce(join_condition,''), coalesce(cardinality,''),
               coalesce(confidence,''), coalesce(validation_level,''), coalesce(validation_status,''),
               coalesce(validation_metrics,''), coalesce(note,''), coalesce(validation_note,'')
               from asset.asset_relations order by id""")):
        w.writerow(row)

db.close()
print("exported")

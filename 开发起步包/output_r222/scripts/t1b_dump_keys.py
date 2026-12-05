"""222 T1-S1.5 辅助：导出平台表/列键集合（只读），供关系草稿分桶判存在性。

输出 /tmp/r222/out/platform_keys.json：
  tables: [{system_code, source_code, schema_name, table_name}]
  columns_by_st: {"UPPER(schema)|UPPER(table)": [UPPER(col), ...]}  （跨系统同名表合并，仅作存在性判定口径）
  bare_unique: {UPPER(table): "system_code|schema|table"}  （裸表名全库唯一索引）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, "/app")
from app.core.db import engine
from sqlalchemy import text

OUT = Path("/tmp/r222/out")
OUT.mkdir(parents=True, exist_ok=True)

with engine.connect() as conn:
    conn.execute(text("SET TRANSACTION READ ONLY"))
    tables = conn.execute(text(
        "SELECT system_code, source_code, schema_name, table_name FROM asset.asset_tables "
        "WHERE schema_name IS NOT NULL AND table_name IS NOT NULL")).mappings().all()
    cols = conn.execute(text(
        "SELECT DISTINCT schema_name, table_name, upper(column_name) AS col "
        "FROM asset.asset_columns "
        "WHERE schema_name IS NOT NULL AND table_name IS NOT NULL AND column_name IS NOT NULL")).mappings().all()

columns_by_st: dict[str, list[str]] = {}
for c in cols:
    key = f"{(c['schema_name'] or '').upper()}|{(c['table_name'] or '').upper()}"
    columns_by_st.setdefault(key, [])
    if c["col"] not in columns_by_st[key]:
        columns_by_st[key].append(c["col"])

bare: dict[str, list[str]] = {}
for t in tables:
    bare.setdefault((t["table_name"] or "").upper(), [])
    tag = f"{t['system_code']}|{t['schema_name']}|{t['table_name']}"
    if tag not in bare[(t["table_name"] or "").upper()]:
        bare[(t["table_name"] or "").upper()].append(tag)
bare_unique = {k: v[0] for k, v in bare.items() if len(v) == 1}

payload = {
    "generated_at_hint": "container-run",
    "table_count": len(tables),
    "tables": [dict(t) for t in tables],
    "columns_by_st": columns_by_st,
    "bare_unique": bare_unique,
}
(OUT / "platform_keys.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
print(f"[out] platform_keys.json tables={len(tables)} col_keys={len(columns_by_st)} bare_unique={len(bare_unique)}")

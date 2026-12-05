# -*- coding: utf-8 -*-
"""222 T5 辅助：导出平台表主键与列类型（只读），供 S5.1/S5.2 离线判定。

输出 /tmp/r222/out/platform_pk_types.json：
  tables: {(system|source|SCH|TAB): {"pk": "COL1,COL2", "cols": {COL: data_type}}}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import engine  # noqa: E402

OUT = Path("/tmp/r222/out")
OUT.mkdir(parents=True, exist_ok=True)

with engine.connect() as conn:
    conn.execute(text("SET TRANSACTION READ ONLY"))
    tabs = conn.execute(text("""
        SELECT system_code, source_code, schema_name, table_name, coalesce(pk,'') AS pk
        FROM asset.asset_tables
        WHERE schema_name IS NOT NULL AND table_name IS NOT NULL""")).mappings().all()
    cols = conn.execute(text("""
        SELECT system_code, source_code, schema_name, table_name,
               upper(column_name) AS col, upper(data_type) AS dt
        FROM asset.asset_columns
        WHERE system_code IS NOT NULL AND source_code IS NOT NULL
          AND schema_name IS NOT NULL AND table_name IS NOT NULL AND column_name IS NOT NULL""")).mappings().all()

payload: dict[str, dict] = {}
for t in tabs:
    key = f"{t['system_code']}|{t['source_code']}|{(t['schema_name'] or '').upper()}|{(t['table_name'] or '').upper()}"
    payload[key] = {"pk": (t["pk"] or "").upper(), "cols": {}}
for c in cols:
    key = f"{c['system_code']}|{c['source_code']}|{(c['schema_name'] or '').upper()}|{(c['table_name'] or '').upper()}"
    if key in payload:
        payload[key]["cols"][c["col"]] = c["dt"]

(OUT / "platform_pk_types.json").write_text(
    json.dumps(payload, ensure_ascii=False), encoding="utf-8")
print(f"[out] platform_pk_types.json tables={len(payload)}")

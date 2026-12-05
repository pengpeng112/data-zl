# -*- coding: utf-8 -*-
"""222 T4：DATA_CENTER 字典目录首查（计划 §5-S4.1 点名的第一条 SQL，经平台受控连接器只读）。

SELECT 字典名称, COUNT(*) AS n FROM CDA.CDA_DICTIONARY GROUP BY 字典名称
输出 /tmp/r222/out/t4_cda_dict_catalog.json。单条只读，用时计入该源预算。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.models.asset_system import AssetDataSource  # noqa: E402
from app.services.db_connectors import DB_CONNECTOR_MAP, transport_kwargs  # noqa: E402
from app.services.credentials import resolve  # noqa: E402

OUT = Path("/tmp/r222/out")
OUT.mkdir(parents=True, exist_ok=True)

db = SessionLocal()
src = db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == "ods_8_216"))
db.close()
cls = DB_CONNECTOR_MAP.get((src.db_type or "").lower())
user, password = resolve(src.credential_ref)
conn = cls(host=src.target_host or "", port=src.port or 0,
           database=src.service_name or src.database_name or "",
           user=user or "", password=password or "",
           connection_mode=src.connection_mode or "direct",
           timeout_ms=15000,
           **transport_kwargs(src.db_type, src.connection_options))
conn.connect()
t0 = time.monotonic()
try:
    rows = conn.execute_readonly(
        'SELECT "字典名称" AS dict_name, COUNT(*) AS n FROM "CDA"."CDA_DICTIONARY" '
        'GROUP BY "字典名称" ORDER BY n DESC', max_rows=500)
    elapsed = time.monotonic() - t0
    data = [{"dict_name": r.get("dict_name"), "n": int(r.get("n") or 0)} for r in rows]
    (OUT / "t4_cda_dict_catalog.json").write_text(
        json.dumps({"source": "ods_8_216", "elapsed_seconds": round(elapsed, 1),
                    "dict_count": len(data), "catalog": data}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"[out] t4_cda_dict_catalog.json dicts={len(data)} elapsed={elapsed:.1f}s")
finally:
    try:
        conn.close()
    except Exception:
        pass

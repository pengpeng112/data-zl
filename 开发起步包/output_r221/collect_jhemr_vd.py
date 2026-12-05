# -*- coding: utf-8 -*-
"""JHEMR 值域活源采集 v2（容器内，平台受控连接器 vastbase 只读）。
修复：标识符按存储大小写加引号；单条报错后重连避免事务中止级联；
大表(>500万)用前 20 万行采样（method 标注）。"""
import json
import sys

sys.path.insert(0, "/app")
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models.asset_system import AssetDataSource
from app.services.db_connectors import DB_CONNECTOR_MAP, transport_kwargs
from app.services.credentials import resolve

SRC = "jhemr_vastbase_10_10_8_177"
cands = json.load(open("/tmp/jhemr_candidates.json", encoding="utf-8"))["candidates"]

db = SessionLocal()
src = db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == SRC))
db.close()
cls = DB_CONNECTOR_MAP.get((src.db_type or "").lower())
user, password = resolve(src.credential_ref)

def new_conn():
    c = cls(host=src.target_host or "", port=src.port or 0,
            database=src.service_name or src.database_name or "",
            user=user or "", password=password or "",
            connection_mode=src.connection_mode or "direct",
            **transport_kwargs(src.db_type, src.connection_options))
    c.connect()
    return c

conn = new_conn()

def q(sql, max_rows=60):
    global conn
    try:
        return conn.execute_readonly(sql, params={}, max_rows=max_rows)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass
        conn = new_conn()
        raise

def qi(*parts):
    return ".".join(f'"{p}"' for p in parts)

out = {"source": SRC, "tables_size": {}, "distributions": {}, "dict_pairs": {}, "errors": {}}

tables = sorted({(c[0], c[1]) for c in cands})
for sch, tab in tables:
    try:
        rows = q(f"SELECT reltuples::bigint AS n FROM pg_class WHERE relname = '{tab}'", 5)
        out["tables_size"][f"{sch}.{tab}"] = int(list(rows[0].values())[0]) if rows else None
    except Exception as e:
        out["tables_size"][f"{sch}.{tab}"] = f"ERR {str(e)[:80]}"

BIG = 5_000_000

def norm(v):
    return "(null)" if v is None else str(v)[:80]

for sch, tab, col, dtype, length, cn in cands:
    key = f"{sch}.{tab}.{col}"
    fq = qi(sch, tab)
    size = out["tables_size"].get(f"{sch}.{tab}")
    sampled = isinstance(size, int) and size > BIG
    try:
        if sampled:
            sql = (f"SELECT v, COUNT(*) AS c FROM (SELECT \"{col}\" AS v FROM {fq} LIMIT 200000) s "
                   f"GROUP BY v ORDER BY c DESC")
        else:
            sql = f"SELECT \"{col}\" AS v, COUNT(*) AS c FROM {fq} GROUP BY \"{col}\" ORDER BY c DESC"
        rows = q(sql, 51)
        items = [(norm(list(r.values())[0]), int(list(r.values())[1])) for r in rows]
        if not items:
            out["distributions"][key] = {"distinct_observed": 0, "values": [], "note": "空表/无行"}
            continue
        more = len(items) > 50
        out["distributions"][key] = {
            "distinct_observed": len(items), "truncated_over_50": more,
            "values": items[:50], "high_cardinality": more,
            "method": f"sample_first_200k (reltuples={size})" if sampled else "full_group_by",
        }
    except Exception as e:
        out["errors"][key] = str(e)[:150]

dict_tabs = sorted({(c[0], c[1], c[2]) for c in cands if "dict" in c[1].lower()})
for sch, tab, code_col in dict_tabs:
    try:
        rows = q(f"SELECT column_name FROM information_schema.columns WHERE table_schema='{sch}' AND table_name='{tab}' ORDER BY ordinal_position", 60)
        cols = [list(r.values())[0] for r in rows]
        name_col = next((c for c in cols if c != code_col and ("name" in c.lower() or c.lower().endswith("mc") or "memo" in c.lower() or "mean" in c.lower())), None)
        if name_col:
            rows = q(f"SELECT \"{code_col}\" AS k, \"{name_col}\" AS v FROM {qi(sch, tab)} LIMIT 200", 201)
            pairs = [(norm(list(r.values())[0]), norm(list(r.values())[1])) for r in rows]
            out["dict_pairs"][f"{sch}.{tab}.{code_col}->{name_col}"] = pairs
    except Exception as e:
        out["errors"][f"DICT {sch}.{tab}"] = str(e)[:150]

try:
    conn.close()
except Exception:
    pass
json.dump(out, open("/tmp/jhemr_vd_collected.json", "w", encoding="utf-8"), ensure_ascii=False)
print(json.dumps({
    "tables": len(tables), "distributions": len(out["distributions"]),
    "dict_pairs": len(out["dict_pairs"]), "errors": len(out["errors"]),
    "sampled": sum(1 for v in out["distributions"].values() if "sample" in str(v.get("method", ""))),
    "high_cardinality": sum(1 for v in out["distributions"].values() if v.get("high_cardinality")),
    "empty": sum(1 for v in out["distributions"].values() if v.get("distinct_observed") == 0),
}, ensure_ascii=False))

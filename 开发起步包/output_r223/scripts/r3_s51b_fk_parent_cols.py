# -*- coding: utf-8 -*-
"""223-R3 S3.2（夜间 22:00–06:00）S5.1b：Oracle 声明外键父列字典补查——每 (源, owner) 严格 1 条查询。

输入：--in-csv（默认 /tmp/r223/r3/in/fk_parent_cols_unresolved.csv，S3.1 产物 350 条）
输出：<out-dir>/r3_declared_fk_final.csv   还原父列的声明外键（confidence='A'，validation_status='declared_fk'）
      <out-dir>/s51b_skip_log.json
硬闸：只查 unresolved 涉及的 Oracle 源与 owner；**严禁触碰 HRP**（输入出现 HRP 即拒跑）；
      每源 ≤ 8 条、timeout 15s、间隔 1s；只发单条 SELECT（绑定参数）；返回行数 ≥ 10000 视为截断，该 owner 弃用。
时段：--mode run 自检平台库当前时间（Asia/Shanghai），窗外拒绝；用户明示免夜间时加 --allow-daytime "<授权原文>"。

--mode plan：只读平台，打印将查询的 (源, owner, 条数)，不触源。
"""
import argparse
import csv
import json
import sys
import time
from collections import Counter, OrderedDict, defaultdict
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import select, text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.models.asset_system import AssetDataSource  # noqa: E402
from app.services.credentials import resolve  # noqa: E402
from app.services.db_connectors import DB_CONNECTOR_MAP, transport_kwargs  # noqa: E402

FK_SQL = " ".join("""
    SELECT r.constraint_name AS fk_name, r.table_name AS child_table,
           p.owner AS parent_owner, p.table_name AS parent_table,
           pc.column_name AS parent_col, pc.position AS pos
      FROM all_constraints r
      JOIN all_constraints p ON p.owner = r.r_owner AND p.constraint_name = r.r_constraint_name
      JOIN all_cons_columns pc ON pc.owner = p.owner AND pc.constraint_name = p.constraint_name
     WHERE r.owner = :o AND r.constraint_type = 'R'
     ORDER BY r.constraint_name, pc.position
""".split())
MAX_ROWS = 10000

_ap = argparse.ArgumentParser(description="223-R3 S3.2 S5.1b 外键父列字典补查")
_ap.add_argument("--mode", choices=["plan", "run"], required=True)
_ap.add_argument("--in-csv", default="/tmp/r223/r3/in/fk_parent_cols_unresolved.csv")
_ap.add_argument("--out-dir", default="/tmp/r223/r3/out")
_ap.add_argument("--allow-daytime", default="", help="用户明示免夜间窗口的授权原文；为空则窗外拒跑")
A = _ap.parse_args()
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)

rows = list(csv.DictReader(open(A.in_csv, encoding="utf-8-sig")))
by = OrderedDict()
for r in rows:
    by.setdefault((r["source"], r["child"].split(".", 1)[0].strip().upper()), []).append(r)
if any("HRP" in (s or "").upper() or "HRP" in (o or "").upper() for s, o in by):
    print("[ABORT] 输入含 HRP，按 223 §3.2 严禁触碰，拒跑")
    sys.exit(2)

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
hour = db.execute(text("SELECT extract(hour from (now() AT TIME ZONE 'Asia/Shanghai'))::int")).scalar()
sysmap = defaultdict(list)
for r in db.execute(text(
        "SELECT DISTINCT system_code, source_code FROM asset.asset_tables "
        "WHERE source_code IN ('" + "','".join(sorted({s for s, _ in by})) + "')")).mappings():
    sysmap[r["source_code"]].append(r["system_code"])
srcs = {}
for s in sorted({s for s, _ in by}):
    srcs[s] = db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == s))
db.rollback()
print("[load] unresolved=%d sources=%d owners=%d db_hour=%d" % (len(rows), len(srcs), len(by), hour))

plan = []
for (s, o), lst in by.items():
    src = srcs.get(s)
    dbt = (src.db_type or "").lower() if src is not None else ""
    plan.append({"source": s, "owner": o, "rows": len(lst), "db_type": dbt,
                 "ok": dbt == "oracle" and src is not None})
for p in plan:
    print("[plan] %s %s rows=%d db_type=%s %s" % (p["source"], p["owner"], p["rows"], p["db_type"],
                                                  "" if p["ok"] else "<- 跳过(非 Oracle 或平台无此源)"))
if len(plan) > 8 * len(srcs):
    print("[ABORT] 每 owner 1 条将超出每源 8 条预算")
    sys.exit(2)
if A.mode == "plan":
    print("[DONE] plan 未触源")
    sys.exit(0)
if not (hour >= 22 or hour < 6) and not A.allow_daytime.strip():
    print("[ABORT] 当前不在 22:00–06:00 夜间窗口（平台库时间 %d 点）；用户明示免夜间请加 --allow-daytime" % hour)
    sys.exit(2)

skip = defaultdict(list)
final, idx = [], {}
per_source_q = Counter()
conn_cache = {}


def conn_for(s):
    if s in conn_cache:
        return conn_cache[s]
    src = srcs[s]
    cls = DB_CONNECTOR_MAP.get((src.db_type or "").lower())
    user, password = resolve(src.credential_ref)
    if not user and src.credential_ref:
        try:
            content = (Path("/etc/data-asset/credentials") / src.credential_ref).read_text().strip()
            if ":" in content:
                user, password = content.split(":", 1)
        except OSError:
            pass
    if not user:
        raise RuntimeError("凭据解析为空")
    c = cls(host=src.target_host or "", port=src.port or 0,
            database=src.service_name or src.database_name or "", user=user, password=password,
            connection_mode=src.connection_mode or "direct", timeout_ms=15000,
            **transport_kwargs(src.db_type, src.connection_options))
    c.connect()
    conn_cache[s] = c
    return c


try:
    for (s, o), lst in by.items():
        p = next(x for x in plan if x["source"] == s and x["owner"] == o)
        if not p["ok"]:
            for r in lst:
                skip["source_not_oracle_or_unknown"].append("%s|%s" % (r["fk_name"], r["child"]))
            continue
        if per_source_q[s] >= 8:
            for r in lst:
                skip["budget_exhausted"].append("%s|%s" % (r["fk_name"], r["child"]))
            continue
        time.sleep(1)
        per_source_q[s] += 1
        try:
            res = conn_for(s).execute_readonly(FK_SQL, {"o": o}, max_rows=MAX_ROWS)
        except Exception as exc:  # noqa: BLE001
            for r in lst:
                skip["query_fail"].append("%s|%s|%s" % (r["fk_name"], r["child"], str(exc)[:80]))
            conn_cache.pop(s, None)
            continue
        if len(res) >= MAX_ROWS:
            for r in lst:
                skip["truncated_gt_10000"].append("%s|%s" % (r["fk_name"], r["child"]))
            continue
        m = defaultdict(lambda: {"parent": "", "cols": []})
        for x in res:
            d = {str(k2).lower(): v for k2, v in dict(x).items()}   # Oracle 连接器返回键为大写
            k = (str(d["child_table"]).upper(), str(d["fk_name"]).upper())
            m[k]["parent"] = ("%s.%s" % (d["parent_owner"], d["parent_table"])).upper()
            m[k]["cols"].append((int(d["pos"]), str(d["parent_col"]).upper()))
        print("[ok] %s %s fk_rows=%d fk_count=%d" % (s, o, len(res), len(m)))
        for r in lst:
            hit = m.get((r["child"].split(".", 1)[1].strip().upper(), r["fk_name"].strip().upper()))
            cc = [c.strip().upper() for c in r["child_cols"].split("+") if c.strip()]
            if not hit:
                skip["fk_not_found"].append("%s|%s" % (r["fk_name"], r["child"]))
            elif hit["parent"] != r["parent"].strip().upper():
                skip["parent_mismatch"].append("%s|%s|%s!=%s" % (r["fk_name"], r["child"], hit["parent"], r["parent"]))
            elif len(hit["cols"]) != len(cc):
                skip["col_count_mismatch"].append("%s|%s|%d!=%d" % (r["fk_name"], r["child"], len(hit["cols"]), len(cc)))
            else:
                sc = sysmap.get(s, [""])
                final.append(OrderedDict([
                    ("source", s), ("system_code", sc[0]), ("source_code", s),
                    ("from_schema_name", r["child"].split(".", 1)[0]), ("from_table_name", r["child"].split(".", 1)[1]),
                    ("from_columns", r["child_cols"]), ("to_schema_name", r["parent"].split(".", 1)[0]),
                    ("to_table_name", r["parent"].split(".", 1)[1]),
                    ("to_columns", "+".join(c for _, c in sorted(hit["cols"]))),
                    ("relation_scope", "r223_t5_declared_fk"), ("confidence", "A"),
                    ("note", "S5.1b 字典补查：按 fk_name 精确直查父约束列（223 §3.2）"),
                    ("validation_status", "declared_fk")]))
finally:
    for c in conn_cache.values():
        try:
            c.close()
        except Exception:  # noqa: BLE001
            pass

with open(OUT / "r3_declared_fk_final.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(final[0].keys()) if final else
                       ["source", "system_code", "source_code", "from_schema_name", "from_table_name", "from_columns",
                        "to_schema_name", "to_table_name", "to_columns", "relation_scope", "confidence", "note",
                        "validation_status"])
    w.writeheader()
    w.writerows(final)
(OUT / "s51b_skip_log.json").write_text(json.dumps(dict(skip), ensure_ascii=False, indent=1), encoding="utf-8")
print("[DONE] resolved=%d skip=%s queries=%s -> %s" % (len(final), dict((k, len(v)) for k, v in skip.items()),
                                                        dict(per_source_q), OUT))

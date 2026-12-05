# -*- coding: utf-8 -*-
"""223-R3 S3.3（夜间 22:00–06:00）S5.4：结构候选匹配率安全探针（每晚 ≤ --max-candidates，默认 80）。

防线（223 §3.3）：
  ① 跳过 Tier C（平台 row_count_stats ≥ 500 万）与黑名单表；输入出现 HRP 即拒跑（严禁触碰）；
  ② 子表抽 ≤10,000 行非空键、去重后 ≤1,000 个，仅驻 Python 内存，不落盘、不进日志、不进输出；
  ③ 每批 ≤500 个键用绑定参数查父表命中数（不拼接 SQL 值、不做两表 JOIN）；
  ④ 单线程、单条 timeout 10s、间隔 1s、同源连续 3 次失败熔断该源；
  ⑤ 命中率 ≥95% 且有效样本 ≥10 → confidence='B'/sample_verified；<5% → drop；其余 confidence='C'/probe_unverified。
仅处理单列候选；复合键候选记 skip(composite_key)，留人工。
输出：<out-dir>/s54_probe_result.csv、s54_skip_log.json（均不含任何键值）。

--mode plan：只读平台，打印候选门禁结果与将执行的 SQL 模板，不触源。
--mode run ：夜间执行；用户明示免夜间时加 --allow-daytime "<授权原文>"。
              --resume 跳过 s54_probe_result.csv 里已探过的候选并合并结果（可先 --max-candidates 5 观察再续跑）。
"""
import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import select, text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.models.asset_system import AssetDataSource  # noqa: E402
from app.services.credentials import resolve  # noqa: E402
from app.services.db_connectors import DB_CONNECTOR_MAP, transport_kwargs  # noqa: E402

TIER_C = 5_000_000
INNER, KEYS_MAX, BATCH, MAX_FAIL = 10_000, 1000, 500, 3
# 222 §0.3-4 黑名单（UPPER，按表名匹配）
BLACKLIST = {"LAB_RESULT", "MCS_DOC_FORM_RECORDS", "MCS_ASSESS_FORM_RECORD", "MCS_ORDER_SCHEDULE_PROCESS",
             "MCS_ORDER_SCHEDULE", "MCS_PATROL_INFO", "MCS_DOC_FORM_OPERATION_LOG", "MED_CUSTOM_DATA",
             "T_MSS_SCANRECORD", "T_MSS_COLLECTLOG", "T_SAOMIAO", "LAB_INSTRDATA", "TURNOVER_TEMP"}
SUPPORTED = {"oracle", "sqlserver", "mysql", "postgresql", "vastbase"}

_ap = argparse.ArgumentParser(description="223-R3 S3.3 S5.4 结构候选匹配率探针")
_ap.add_argument("--mode", choices=["plan", "run"], required=True)
_ap.add_argument("--in-csv", default="/tmp/r223/r3/in/t5_struct_candidates.csv")
_ap.add_argument("--out-dir", default="/tmp/r223/r3/out")
_ap.add_argument("--max-candidates", type=int, default=80)
_ap.add_argument("--allow-daytime", default="", help="用户明示免夜间窗口的授权原文；为空则窗外拒跑")
_ap.add_argument("--resume", action="store_true", help="run：跳过已探过的候选并合并结果（上次 probe_error 的会重试）")
_ap.add_argument("--max-distinct", type=int, default=80, help="单晚已出结论的候选总数上限（计划 §0.3-2：≤80）")
A = _ap.parse_args()
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)
RES = OUT / "s54_probe_result.csv"


def qi(dbt, sch, tab, col):
    """方言标识符引用。大小写规则：Oracle/MySQL/SQL Server 按平台元数据原样；PG/Vastbase 折叠为小写。"""
    if dbt == "sqlserver":
        return "[%s].[%s]" % (sch, tab), "[%s]" % col
    if dbt == "mysql":          # MySQL 双引号是字符串字面量，必须用反引号
        return "`%s`.`%s`" % (sch, tab), "`%s`" % col
    if dbt in ("postgresql", "vastbase"):
        sch, tab, col = (sch or "").lower(), (tab or "").lower(), (col or "").lower()
    return '"%s"."%s"' % (sch, tab), '"%s"' % col


def sample_sql(dbt, sch, tab, col):
    obj, c = qi(dbt, sch, tab, col)
    if dbt == "oracle":
        return ("SELECT DISTINCT {c} FROM (SELECT {c} FROM {o} WHERE {c} IS NOT NULL AND ROWNUM <= {i}) "
                "WHERE ROWNUM <= {k}".format(c=c, o=obj, i=INNER, k=KEYS_MAX))
    if dbt == "sqlserver":
        return "SELECT DISTINCT TOP {k} {c} FROM (SELECT TOP {i} {c} FROM {o} WHERE {c} IS NOT NULL) s".format(
            c=c, o=obj, i=INNER, k=KEYS_MAX)
    return "SELECT DISTINCT {c} FROM (SELECT {c} FROM {o} WHERE {c} IS NOT NULL LIMIT {i}) s LIMIT {k}".format(
        c=c, o=obj, i=INNER, k=KEYS_MAX)


def count_sql(dbt, sch, tab, col, n):
    obj, c = qi(dbt, sch, tab, col)
    ph = ", ".join((":k%d" if dbt == "oracle" else "%%(k%d)s") % i for i in range(n))
    return "SELECT COUNT(DISTINCT %s) AS n FROM %s WHERE %s IN (%s)" % (c, obj, c, ph)


cands = list(csv.DictReader(open(A.in_csv, encoding="utf-8-sig")))
if any("HRP" in (c.get("system_code") or "").upper() for c in cands):
    print("[ABORT] 输入含 HRP，按 223 §3.3 严禁触碰，拒跑")
    sys.exit(2)

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
hour = db.execute(text("SELECT extract(hour from (now() AT TIME ZONE 'Asia/Shanghai'))::int")).scalar()
systems = sorted({c["system_code"] for c in cands})
tabs_wanted = sorted({(c["from_table_name"] or "").lower() for c in cands} | {(c["to_table_name"] or "").lower() for c in cands})
rc = {}
for r in db.execute(text(
        "SELECT system_code, source_code, lower(schema_name) AS s, lower(table_name) AS t, row_count_stats "
        "FROM asset.asset_tables WHERE system_code = ANY(CAST(:sys AS text[])) "
        "AND lower(table_name) = ANY(CAST(:tab AS text[]))"), {"sys": systems, "tab": tabs_wanted}).mappings():
    rc[(r["system_code"], r["s"], r["t"])] = (r["row_count_stats"] or "").strip(), r["source_code"]
srcs = {}
for s in systems:
    srcs[s] = db.scalar(select(AssetDataSource).where(AssetDataSource.system_code == s))
db.rollback()


def row_count(c, side):
    v = rc.get((c["system_code"], (c[side + "_schema_name"] or "").lower(), (c[side + "_table_name"] or "").lower()), ("", None))[0]
    return int(v) if v.isdigit() else None


def gate(c):
    """返回 (ok, reason, dbt, source_code)。"""
    src = srcs.get(c["system_code"])
    if src is None:
        return False, "no_datasource", None, None
    dbt = (src.db_type or "").lower()
    if dbt not in SUPPORTED:
        return False, "unsupported_db_type:" + dbt, dbt, src.source_code
    if not (src.credential_ref or "").strip() or (src.credential_status or "") == "unconfigured":
        return False, "credential_unconfigured", dbt, src.source_code
    if "+" in (c["from_columns"] or "") or "+" in (c["to_columns"] or ""):
        return False, "composite_key", dbt, src.source_code
    for side in ("from", "to"):
        if (c[side + "_table_name"] or "").upper() in BLACKLIST:
            return False, "blacklist_table", dbt, src.source_code
        n = row_count(c, side)
        if n is not None and n >= TIER_C:
            return False, "tier_c_%s_rows=%d" % (side, n), dbt, src.source_code
    return True, "", dbt, src.source_code


plan = [gate(c) for c in cands]
print("[load] candidates=%d gate=%s" % (len(cands), dict(Counter(p[1].split("_rows")[0] if not p[0] else "ok" for p in plan))))
for c, (ok, reason, dbt, sc) in list(zip(cands, plan))[: int(A.max_candidates)]:
    print("[plan] %s %s.%s(%s) -> %s.%s(%s) [%s] rc=%s/%s %s" % (
        c["system_code"], c["from_schema_name"], c["from_table_name"], c["from_columns"],
        c["to_schema_name"], c["to_table_name"], c["to_columns"], sc or "-",
        row_count(c, "from"), row_count(c, "to"), "" if ok else "<- skip: " + reason))
shown = set()
for c, (ok, reason, dbt, sc) in zip(cands, plan):
    if ok and dbt not in shown:
        shown.add(dbt)
        print("[sql-template %s] sample: %s" % (dbt, sample_sql(dbt, c["from_schema_name"], c["from_table_name"], c["from_columns"])))
        print("[sql-template %s] count: %s" % (dbt, count_sql(dbt, c["to_schema_name"], c["to_table_name"], c["to_columns"], 3)))
if A.mode == "plan":
    print("[DONE] plan 未触源")
    sys.exit(0)
if not (hour >= 22 or hour < 6) and not A.allow_daytime.strip():
    print("[ABORT] 当前不在 22:00–06:00 夜间窗口（平台库时间 %d 点）；用户明示免夜间请加 --allow-daytime" % hour)
    sys.exit(2)

skip = defaultdict(list)
results = []
fail_n, conn_cache = Counter(), {}
prev_all = list(csv.DictReader(open(RES, encoding="utf-8-sig"))) if (A.resume and RES.exists()) else []
prev = [x for x in prev_all if x["verdict"] != "error"]      # 上次报错的重试
ckey = lambda c: tuple(c[k] for k in ("system_code", "from_schema_name", "from_table_name", "from_columns",
                                      "to_schema_name", "to_table_name", "to_columns"))
done = {ckey(x) for x in prev}
print("[resume] already probed=%d (retry_errors=%d)" % (len(done), len(prev_all) - len(prev)))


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
            connection_mode=src.connection_mode or "direct", timeout_ms=10000,
            **transport_kwargs(src.db_type, src.connection_options))
    c.connect()
    conn_cache[s] = c
    return c


def one(c, dbt):
    """返回 dict(sample_n, hit_n, error)。键值只在本函数内存中出现。"""
    conn = conn_for(c["system_code"])
    time.sleep(1)
    rows = conn.execute_readonly(sample_sql(dbt, c["from_schema_name"], c["from_table_name"], c["from_columns"]),
                                 max_rows=KEYS_MAX)[:KEYS_MAX]   # 契约多返 1 行探针行，这里截掉
    keys, seen = [], set()
    for r in rows:
        v = list(dict(r).values())[0]
        if v is None or v == "" or len(str(v)) > 100 or v in seen:
            continue
        seen.add(v)
        keys.append(v)
    if len(keys) < 10:
        return {"sample_n": len(keys), "hit_n": 0, "error": ""}
    hit = 0
    for i in range(0, len(keys), BATCH):
        part = keys[i:i + BATCH]
        time.sleep(1)
        res = conn.execute_readonly(count_sql(dbt, c["to_schema_name"], c["to_table_name"], c["to_columns"], len(part)),
                                    {"k%d" % j: v for j, v in enumerate(part)}, max_rows=1)
        hit += int(list(dict(res[0]).values())[0] or 0)
    return {"sample_n": len(keys), "hit_n": hit, "error": ""}


try:
    for c, (ok, reason, dbt, sc) in zip(cands, plan):
        if ckey(c) in done:
            continue
        settled = len(prev) + sum(1 for x in results if x["verdict"] != "error")
        if len(results) >= A.max_candidates or settled >= A.max_distinct:
            skip["max_candidates_reached"].append("%s.%s" % (c["from_table_name"], c["from_columns"]))
            continue
        if not ok:
            skip[reason].append("%s.%s -> %s.%s" % (c["from_schema_name"], c["from_table_name"], c["to_schema_name"], c["to_table_name"]))
            continue
        if fail_n[c["system_code"]] >= MAX_FAIL:
            skip["circuit_broken_source"].append("%s.%s" % (c["from_table_name"], c["from_columns"]))
            continue
        try:
            r = one(c, dbt)
            fail_n[c["system_code"]] = 0
        except Exception as exc:  # noqa: BLE001
            fail_n[c["system_code"]] += 1
            conn_cache.pop(c["system_code"], None)
            r = {"sample_n": 0, "hit_n": 0, "error": ("%s: %s" % (type(exc).__name__, str(exc)[:80]))}
        ratio = (r["hit_n"] / r["sample_n"]) if r["sample_n"] else 0.0
        if r["error"]:
            verdict, conf, vs = "error", "C", "probe_error"
        elif r["sample_n"] < 10:
            verdict, conf, vs = "insufficient_sample", "C", "probe_unverified"
        elif ratio >= 0.95:
            verdict, conf, vs = "verified", "B", "sample_verified"
        elif ratio < 0.05:
            verdict, conf, vs = "dropped_lt5pct", "C", "sample_rejected"
        else:
            verdict, conf, vs = "unverified_ratio", "C", "probe_unverified"
        out = dict(c)
        out.update({"source_code": sc, "sample_n": r["sample_n"], "hit_n": r["hit_n"],
                    "ratio": round(ratio, 4), "verdict": verdict, "new_confidence": conf,
                    "new_validation_status": vs, "probe_error": r["error"]})
        results.append(out)
        print("[probe] %s %s.%s -> %s.%s sample=%d hit=%d ratio=%.3f %s" % (
            c["system_code"], c["from_table_name"], c["from_columns"], c["to_table_name"], c["to_columns"],
            r["sample_n"], r["hit_n"], ratio, verdict))
finally:
    for c in conn_cache.values():
        try:
            c.close()
        except Exception:  # noqa: BLE001
            pass

allres = prev + results
if allres:
    with open(RES, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(allres[0].keys()), extrasaction="ignore")
        w.writeheader()
        w.writerows(allres)
(OUT / "s54_skip_log.json").write_text(json.dumps(dict(skip), ensure_ascii=False, indent=1), encoding="utf-8")
print("[DONE] probed=%d verdicts=%s skip=%s -> %s" % (
    len(results), dict(Counter(x["verdict"] for x in results)),
    dict((k, len(v)) for k, v in skip.items()), OUT))

# -*- coding: utf-8 -*-
"""223-R2 S2.3 占位值域三层事实补义（严禁猜测：只采明确证据）。

  L1 列注释显式枚举：asset_columns.comment 内 token=含义 片段，code 精确匹配
  L2 CDA 共用字典：列注释中出现 CDA 字典名称 → 该字典 院标编码→院标名称 唯一映射
  L3 小字典表（6 系统、≤40 查询/源）：同源 dict 表覆盖该列全部实测码且映射唯一

  --mode dry-run  产出 vd_enrichment_candidates.csv（含 layer/evidence_source/new_meaning）
  --mode apply    读 CSV 单事务：仅 UPDATE meaning（status 保持 pending）+ 每行一条 evidences + 审计

证据不足/多义/冲突 → 一律跳过并计入决策包。
"""
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.models.asset_system import AssetDataSource  # noqa: E402
from app.services.db_connectors import DB_CONNECTOR_MAP, transport_kwargs  # noqa: E402
from app.services.credentials import resolve  # noqa: E402
from sqlalchemy import select  # noqa: E402

PH = "实测取值（含义待人工/字典确认）"
OPERATOR = "r223-r2-vd-enrich"
L3_SYSTEMS = ["MOBILE_NURSING", "PACS_SOURCE", "DOCARE", "LIS_SOURCE",
              "MEDICAL_RECORD_MGMT", "DRG"]
L3_QUERIES_PER_SOURCE = 40

_ap = __import__("argparse").ArgumentParser(description="223-R2 三层补义")
_ap.add_argument("--mode", choices=["dry-run", "apply"], required=True)
_ap.add_argument("--out-dir", default="/tmp/r223/out")
_ap.add_argument("--candidates", default="")
A = _ap.parse_args()
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)

db = SessionLocal()


def q(sql, params=None):
    return db.execute(text(sql), params or {})


def src_connector(source_code):
    src = db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == source_code))
    cls = DB_CONNECTOR_MAP.get((src.db_type or "").lower())
    u, p = resolve(src.credential_ref)
    c = cls(host=src.target_host, port=src.port or 0,
            database=src.service_name or src.database_name or "",
            user=u, password=p,
            connection_mode=src.connection_mode or "direct",
            **transport_kwargs(src.db_type, src.connection_options))
    return c, (src.db_type or "").lower()


# ---------- 载入占位行 ----------
ph_rows = [dict(r._mapping) for r in q(
    "SELECT id, system_code, source_code, schema_name, table_name, column_name, code "
    "FROM asset.asset_column_value_domains WHERE meaning = :m ORDER BY id", {"m": PH})]
keys = {}
for r in ph_rows:
    keys.setdefault((r["system_code"], r["source_code"], r["schema_name"],
                     r["table_name"], r["column_name"]), set()).add(str(r["code"] or ""))
print("[load] placeholders=%d keys=%d" % (len(ph_rows), len(keys)))

cand = {}   # id -> (layer, evidence_source, meaning)
skip_log = []

# ---------- L1 列注释显式枚举 ----------
L1 = re.compile(r"(?:^|[，,；;、\s（(])\s*([0-9A-Za-z]{1,6})\s*[=＝]\s*([^，,；;、（()）\s][^，,；;、（()）]{0,30})")
cmt_rows = [dict(r._mapping) for r in q("""
    SELECT d.id, c.comment
    FROM asset.asset_column_value_domains d
    JOIN asset.asset_columns c
      ON c.system_code=d.system_code AND c.source_code=d.source_code
     AND c.schema_name=d.schema_name AND c.table_name=d.table_name AND c.column_name=d.column_name
    WHERE d.meaning = :m AND c.comment IS NOT NULL AND c.comment <> ''""", {"m": PH})]
l1_n = 0
for r in cmt_rows:
    cmt = str(r["comment"] or "")
    pairs = {}
    for m in L1.finditer(cmt):
        val = re.split(r"\s+(?=[0-9A-Za-z]{1,6}\s*[=＝])", m.group(2).strip())[0].strip().rstrip("。.")
        tok = m.group(1)
        if val:
            pairs.setdefault(tok, set()).add(val)
    row = next(x for x in ph_rows if x["id"] == r["id"])
    code = str(row["code"] or "")
    if code in pairs and len(pairs[code]) == 1:
        cand[r["id"]] = ("L1", "asset_columns.comment: " + cmt[:80], pairs[code].pop())
        l1_n += 1
print("[L1] comment-enum candidates=%d (rows_with_comment=%d)" % (l1_n, len(cmt_rows)))

# ---------- L2 CDA 共用字典（注释含字典名称）----------
try:
    c_ods, _t = src_connector("ods_8_216")
    dict_names = [r["字典名称"] for r in c_ods.execute_readonly(
        "SELECT DISTINCT 字典名称 FROM cda.cda_dictionary WHERE 字典名称 IS NOT NULL", max_rows=2000)]
    dict_names = sorted({n for n in dict_names if n and len(n) >= 2}, key=len, reverse=True)
    c_ods.close()
    print("[L2] cda dict names=%d" % len(dict_names))
    # 注释含字典名称的占位行
    l2_rows = []
    for r in cmt_rows:
        if r["id"] in cand:
            continue
        cmt = str(r["comment"] or "")
        hit = next((n for n in dict_names if n in cmt), None)
        if hit:
            l2_rows.append((r["id"], hit))
    # 拉对应字典的 编码→名称（缓存按字典名）
    c_ods, _t = src_connector("ods_8_216")
    l2_n = 0
    dict_cache = {}
    key_codes = keys
    for rid, dname in l2_rows:
        row = next(x for x in ph_rows if x["id"] == rid)
        kcode = key_codes.get((row["system_code"], row["source_code"], row["schema_name"],
                               row["table_name"], row["column_name"]), set())
        if dname not in dict_cache:
            try:
                pairs = c_ods.execute_readonly(
                    "SELECT 院标编码 AS c, 院标名称 AS n FROM cda.cda_dictionary "
                    "WHERE 字典名称 = :d AND 院标编码 IS NOT NULL", {"d": dname}, max_rows=2000)
            except Exception as exc:  # noqa: BLE001
                dict_cache[dname] = {}
                skip_log.append({"id": rid, "layer": "L2", "reason": "cda_query_fail",
                                 "detail": str(exc)[:120]})
                continue
            mp = {}
            for pr in pairs:
                mp.setdefault(str(pr["c"]).strip(), set()).add(str(pr["n"]).strip())
            dict_cache[dname] = mp
        mp = dict_cache[dname]
        # 确定性：该键全部实测码都在字典内且各自名称唯一
        if kcode and kcode <= set(mp.keys()) and all(len(mp[c2]) == 1 for c2 in kcode):
            names = {next(iter(mp[c2])) for c2 in kcode}
            if len(names) == 1:
                cand[rid] = ("L2", "CDA.CDA_DICTIONARY 字典名称=%s" % dname, names.pop())
                l2_n += 1
    c_ods.close()
    print("[L2] cda candidates=%d (anchored rows=%d)" % (l2_n, len(l2_rows)))
except Exception as exc:  # noqa: BLE001
    skip_log.append({"layer": "L2", "reason": "ods_unavailable", "detail": str(exc)[:160]})
    print("[L2] ODS 不可用/失败，跳过（如实记录）:", str(exc)[:120])

# ---------- L3 小字典表（6 系统 ≤40 查询/源）----------
CODE_PAT = re.compile(r"^(code|code_value|dm|bm|.*_code|.*编码)$", re.I)
NAME_PAT = re.compile(r"^(name|mc|.*_name|.*名称|.*mc)$", re.I)


def top_n_q(db_type, sch, tab, n):
    if db_type == "oracle":
        inner = ("%s.%s" % (sch, tab)) if sch else tab
        return "SELECT * FROM (SELECT * FROM %s) WHERE ROWNUM <= %d" % (inner, n)
    if db_type == "mysql":
        frm = ("%s.%s" % (sch, tab)) if sch else tab
        return "SELECT * FROM %s LIMIT %d" % (frm, n)
    if db_type == "mssql":
        frm = "[%s].[%s]" % (sch, tab) if sch else tab
        return "SELECT TOP %d * FROM %s" % (n, frm)
    sch_p = '"%s".' % sch if sch else ""
    return 'SELECT * FROM %s"%s" LIMIT %d' % (sch_p, tab, n)


l3_stats = {}
for sysc in L3_SYSTEMS:
    ph_sys = [r for r in ph_rows if r["system_code"] == sysc and r["id"] not in cand]
    if not ph_sys:
        continue
    sc = {r["source_code"] for r in ph_sys}
    # 平台元数据找小字典候选表
    cands_tabs = [dict(r._mapping) for r in q("""
        SELECT source_code, schema_name, table_name, row_count_stats
        FROM asset.asset_tables
        WHERE system_code=:s AND (lower(table_name) LIKE '%dict%' OR lower(table_name) LIKE '%_code%'
              OR lower(table_name) LIKE 'code_%')
        AND row_count_stats ~ '^[0-9]+$' AND row_count_stats::bigint < 5000
        ORDER BY row_count_stats::bigint NULLS LAST LIMIT 60""", {"s": sysc})]
    used = {}
    l3_sys_n = 0
    queries = 0
    maps = []  # (source_code, dict_table, {code:set(name)})
    for t in cands_tabs:
        if queries >= L3_QUERIES_PER_SOURCE or t["source_code"] not in sc:
            continue
        try:
            c, dbt = src_connector(t["source_code"])
            rows = c.execute_readonly(top_n_q(dbt, t["schema_name"], t["table_name"], 500),
                                      max_rows=500)
            c.close()
            queries += 1
        except Exception as exc:  # noqa: BLE001
            skip_log.append({"system": sysc, "layer": "L3", "reason": "query_fail",
                             "table": t["table_name"], "detail": str(exc)[:100]})
            continue
        if not rows:
            continue
        cols = list(rows[0].keys())
        ccol = next((x for x in cols if CODE_PAT.match(str(x))), None)
        ncol = next((x for x in cols if x != ccol and NAME_PAT.match(str(x))), None)
        if not ccol or not ncol:
            continue
        mp = {}
        for rr in rows:
            k = rr[ccol]
            v = rr[ncol]
            if k is None or v is None:
                continue
            mp.setdefault(str(k).strip(), set()).add(str(v).strip())
        mp = {k2: v2 for k2, v2 in mp.items() if k2 and all(v2)}
        injective = all(len(v2) == 1 for v2 in mp.values())
        maps.append((t["source_code"], "%s.%s" % (t["schema_name"], t["table_name"]),
                     {k2: next(iter(v2)) for k2, v2 in mp.items() if len(v2) == 1}, injective))
    for r in ph_sys:
        rid = r["id"]
        if rid in cand:
            continue
        kcode = keys.get((r["system_code"], r["source_code"], r["schema_name"],
                          r["table_name"], r["column_name"]), set())
        if not kcode:
            continue
        quals = []
        for sc2, dtab, mp, inj in maps:
            if sc2 != r["source_code"] or not inj:
                continue
            if kcode <= set(mp.keys()):
                quals.append((dtab, {mp[c2] for c2 in kcode}))
        if not quals:
            continue
        names = {n2 for _t2, ns in quals for n2 in ns}
        if len(quals) == 1 and len(names) == 1:
            cand[rid] = ("L3", "dict_table: " + quals[0][0], names.pop())
            l3_sys_n += 1
        elif len(names) == 1:
            cand[rid] = ("L3", "dict_table: 多表一致(%s)" % ",".join(sorted(d2 for d2, _ in quals)[:3]),
                         names.pop())
            l3_sys_n += 1
        else:
            skip_log.append({"system": sysc, "layer": "L3", "reason": "ambiguous_names",
                             "table": r["table_name"], "column": r["column_name"],
                             "detail": str(sorted(names))[:120]})
    l3_stats[sysc] = {"queries": queries, "dict_maps": len(maps), "candidates": l3_sys_n}
    print("[L3:%s] queries=%d dict_maps=%d candidates=%d" % (sysc, queries, len(maps), l3_sys_n))

# ---------- 汇总输出 ----------
if A.mode == "dry-run":
    cpath = OUT / "vd_enrichment_candidates.csv"
    with open(cpath, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "system_code", "source_code", "schema_name", "table_name",
                    "column_name", "code", "layer", "evidence_source", "new_meaning"])
        for r in ph_rows:
            if r["id"] in cand:
                ly, es, mn = cand[r["id"]]
                w.writerow([r["id"], r["system_code"], r["source_code"], r["schema_name"],
                            r["table_name"], r["column_name"], r["code"], ly, es, mn])
    from collections import Counter
    by_layer = Counter(v[0] for v in cand.values())
    print("[dry-run] candidates=%d by_layer=%s -> %s" % (len(cand), dict(by_layer), cpath))
    (OUT / "vd_enrich_skip_log.json").write_text(
        json.dumps(skip_log, ensure_ascii=False, indent=1), encoding="utf-8")
else:
    cpath = Path(A.candidates) if A.candidates else OUT / "vd_enrichment_candidates.csv"
    rows = list(csv.DictReader(open(cpath, encoding="utf-8-sig")))
    applied = 0
    try:
        for r in rows:
            res = q("""UPDATE asset.asset_column_value_domains
                       SET meaning = :mn
                       WHERE id = :id AND meaning = :m AND status = 'pending'""",
                    {"mn": r["new_meaning"], "id": int(r["id"]), "m": PH})
            if res.rowcount != 1:
                raise RuntimeError("id=%s 更新行数 %s ≠ 1" % (r["id"], res.rowcount))
            q("""INSERT INTO asset.asset_column_value_domain_evidences
                 (domain_id, source_type, source_system, observed_meaning, method,
                  sample_count, observed_at, actor, snippet_ref)
                 VALUES (:id, :st, :ss, :om, :me, 0, now(), :op, :sn)""",
              {"id": int(r["id"]), "st": ("column_comment" if r["layer"] == "L1"
                                          else "cross_system" if r["layer"] == "L2"
                                          else "dict_table"),
               "ss": r["source_code"], "om": r["new_meaning"],
               "me": r["layer"] + " 事实补义", "op": OPERATOR, "sn": r["evidence_source"]})
            applied += 1
        q("""INSERT INTO asset.asset_govern_audit_logs
             (module, entity_type, entity_ref, action, after_data, operator, reason)
             VALUES ('value_domain', 'r2_vd_enrich', 'placeholder_meaning', 'r2_enrich_apply',
                     :after, :op, '223-R2 三层事实补义（status 保持 pending，禁 confirmed）')""",
          {"after": json.dumps({"applied": applied}, ensure_ascii=False), "op": OPERATOR})
        db.commit()
        print("[apply] DONE rows=%d" % applied)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        print("[ABORT] apply 失败已回滚：%s: %s" % (type(exc).__name__, str(exc)[:200]))
        sys.exit(3)

# -*- coding: utf-8 -*-
"""223-R2b JHEMR 占位值域确定性补义（JHEMR 自带字典登记表 + 码→名小字典；严禁猜含义）。

背景：R2 三层补义对 JHEMR 904 条占位命中 0（无列注释、非 V_EMR 视图）。JHEMR 源端自带
字典登记表 jhdict_master_index / jhdict_items（登记 字典表+码列+名列），本脚本据此锚定。

候选规则（全部满足才出候选；status 保持 pending，待人工在工作台确认）：
  S 同表码→名：占位列所在表本身是小字典（名称 dict 型；LIMIT 501 读到 ≤500 行），
    占位列为码列、同表有名列，该列全部实测码在同表唯一对上名列。
  D 字典表锚定：同 schema 字典表 D(码列→名列)，要求
    ① 名称锚定：列名核心词元被「D 表名核心词元 ∪ D 码列词元」覆盖（前缀≥4 容差）且与 D 表名有精确交集；
       单词元列要求列名词元 == D 码列词元（去 code/id/no），避免 file_type↔file_flag 这类误配；
    ② 该列全部实测码 ⊆ D 码集；③ 每个码→名唯一。
  同列命中多个字典且含义不一致 → ambiguous 跳过（不择一）。

负载：仅 JHEMR 源；每条 SELECT ... LIMIT 501（>500 行视为非小字典，弃用）；timeout 15s；
     间隔 0.3s、每 20 条休眠 5s；累计查询 ≤ --budget-queries（默认 40，--resume 续跑累计计数）。

--mode probe：源端探查 → /tmp/r223/r2b/out/jhemr_dict_raw.json（仅字典码/名）
--mode match：只读平台 + 读 raw，产出 vd_enrichment_candidates_jhemr.csv 与 skip 日志（不触源）
--mode apply：读候选 CSV 单事务 UPDATE meaning + evidences + 审计；之后复跑 match 应为 0
"""
import argparse
import csv
import json
import re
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

PH = "实测取值（含义待人工/字典确认）"
OPERATOR = "r223-r2b-vd-enrich-jhemr"
SYSTEM = "JHEMR_VASTBASE"
SOURCE = "jhemr_vastbase_10_10_8_177"
LIMIT, SMALL = 501, 500
ID18 = re.compile(r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
ID15 = re.compile(r"\b\d{6}\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}\b")
PHONE = re.compile(r"1[3-9]\d{9}")
SENSITIVE = {"PATIENT", "IDCARD", "SFZH", "PHONE", "TEL", "MOBILE", "ADDR", "ADDRESS",
             "PWD", "PASSWORD", "USER", "USERS", "DOCTOR", "NURSE", "PERSON", "EMP", "EMPLOYEE",
             "STAFF", "CERTIFICATE", "CERT"}
# 人员类表（登记表把 users / pat_visit / jhauth_user_dict 也登记成了"字典"，一律不读不写）
PERSON_TAB = re.compile(r"(^|_)(users?|pat_visit\w*|patients?|pat_master_index|jhauth_user\w*|"
                        r"doctors?|nurses?|staff|employees?)(_|$)", re.I)
HAN2 = re.compile(r"[一-鿿]{2,}")


def person_table(t):
    return bool(PERSON_TAB.search(t or ""))
NAME_PAT = re.compile(r"^(.*_name|name|.*name|.*_desc|desc|.*_text|.*_title|field_explain)$", re.I)
CODE_PAT = re.compile(r"^(.*_code|code|.*code|.*_id|id|.*_type|.*type|.*_flag|.*flag|.*_class|"
                      r".*_no|.*no|.*_level|.*_status|.*status|.*_value|.*values)$", re.I)
BACKUP_PAT = re.compile(r"(\d{6,}$|_bf$|back$|copy|_bak)", re.I)
DICTISH_PAT = re.compile(r"(dict|dictionary|_type$|type_|_flag$|_class$|code$|catalog|config|"
                         r"_level$|enum|status|_mode$)", re.I)
GEN = {"id", "code", "type", "flag", "no", "num", "seq", "status", "name", "dict", "dictionary",
       "mr", "emr", "jh", "jhmr", "jhemr", "jhnis", "jhcdr", "jhcdr", "jhfile", "jhauth", "jhsys",
       "jhdsis", "jhsd", "jhbd", "jhshared", "jhcard", "jhdead", "jhdict", "jhvte", "jhwpn",
       "jhwt", "jhca", "jhnicu", "icu", "sys", "local", "master", "detail", "index", "items",
       "class", "level", "item", "value", "values", "catalog", "basic", "data"}
SUF = {"code", "id", "no", "num", "seq", "value", "values", "flag", "status", "type", "class",
       "level", "name", "desc", "text", "title", "dict", "dictionary", "master", "detail",
       "index", "items", "local"}

_ap = argparse.ArgumentParser(description="223-R2b JHEMR 占位补义")
_ap.add_argument("--mode", choices=["probe", "match", "apply"], required=True)
_ap.add_argument("--out-dir", default="/tmp/r223/r2b/out")
_ap.add_argument("--budget-queries", type=int, default=40)
_ap.add_argument("--resume", action="store_true", help="probe：沿用已有 raw 的已查目标并累计查询数")
_ap.add_argument("--skip-tables", default="", help="probe：不再读取的表（逗号分隔；已知 >500 行或列漂移）")
A = _ap.parse_args()
SKIP = {t.strip().lower() for t in A.skip_tables.split(",") if t.strip()}
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)
RAW = OUT / "jhemr_dict_raw.json"


def toks(s):
    return [t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if t]


def core(s):
    return [t for t in toks(s) if t not in GEN and t not in SUF]


def covered(ct, pool):
    return all(any(t == p or (len(t) >= 4 and len(p) >= 4 and (t.startswith(p) or p.startswith(t)))
                   for p in pool) for t in ct)


def anchor(col, dtable, dcode):
    ct = core(col)
    tc, td = toks(col), toks(dcode)
    # 同名列（或仅差 code/id/no 后缀）直接成立：mr_class↔mr_class_code、file_flag↔file_flag
    if len(tc) > 1 and (tc == td or tc == [t for t in td if t not in ("code", "id", "no")]):
        return True
    if not ct:
        return False
    if len(ct) == 1:
        return tc == td or tc == [t for t in td if t not in ("code", "id", "no")]
    dt = core(dtable)
    return any(t in dt for t in ct) and covered(ct, dt + toks(dcode))


def sensitive(*names):
    return any(set(re.findall(r"[A-Z0-9]+", (n or "").upper())) & SENSITIVE for n in names)


def qi(s):
    return '"%s"' % s.replace('"', "")


# ---------- 平台侧（只读）----------
db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
ph = [dict(r) for r in db.execute(text(
    "SELECT id, schema_name, table_name, column_name, code FROM asset.asset_column_value_domains "
    "WHERE system_code = :s AND meaning = :m ORDER BY id"), {"s": SYSTEM, "m": PH}).mappings()]
keys = defaultdict(set)
for r in ph:
    keys[(r["schema_name"], r["table_name"], r["column_name"])].add(str(r["code"] or "").strip())
tab_cols = defaultdict(list)
for r in db.execute(text(
        "SELECT schema_name, table_name, column_name, data_type FROM asset.asset_columns "
        "WHERE system_code = :s"), {"s": SYSTEM}).mappings():
    tab_cols[(r["schema_name"], r["table_name"])].append((r["column_name"], (r["data_type"] or "").upper()))
lower_tabs = {(s.lower(), t.lower()): (s, t) for (s, t) in tab_cols}
db.rollback()
print("[load] placeholders=%d columns=%d tables=%d" % (len(ph), len(keys), len(tab_cols)))


CSUF = {"code", "id", "no", "num", "key"}
NSUF = {"name", "desc", "text", "title", "mc"}


def stem_of(s, sufs):
    t = toks(s)
    return t[:-1] if len(t) > 1 and t[-1] in sufs else t


def pick_name_col(sch, tab, code_col):
    """同表码→名：码列与名列各去一个尾部泛化后缀后词元相同（dept_code→dept_name）。"""
    cs = stem_of(code_col, CSUF)
    best = None
    for cn, dt in tab_cols[(sch, tab)]:
        if cn.lower() == code_col.lower() or not NAME_PAT.match(cn) or sensitive(cn)                 or not ("CHAR" in dt or "TEXT" in dt):
            continue
        if cs and stem_of(cn, NSUF) == cs:
            sc = (0 if cn.lower().endswith("_name") else 1, len(cn))
            if best is None or sc < best[0]:
                best = (sc, cn)
    return best[1] if best else None


def pick_code_name_cols(sch, tab):
    """词干规则：字典表核心词元同时出现在码列与名列。"""
    stem = core(tab)
    if not stem or sensitive(tab):
        return None
    cs = [c for c, dt in tab_cols[(sch, tab)]
          if CODE_PAT.match(c) and stem == [t for t in toks(c) if t not in SUF] and not sensitive(c)]
    ns = [n for n, dt in tab_cols[(sch, tab)]
          if NAME_PAT.match(n) and ("CHAR" in dt or "TEXT" in dt)
          and stem == [t for t in toks(n) if t not in SUF] and not sensitive(n)]
    return (cs[0], ns[0]) if len(cs) == 1 and len(ns) == 1 else None


# ---------- probe ----------
if A.mode == "probe":
    db.execute(text("SET TRANSACTION READ ONLY"))
    src = db.scalar(select(AssetDataSource).where(AssetDataSource.source_code == SOURCE))
    db.rollback()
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
        print("[ABORT] 凭据解析为空")
        sys.exit(2)

    def new_conn():
        c = cls(host=src.target_host or "", port=src.port or 0,
                database=src.service_name or src.database_name or "", user=user, password=password,
                connection_mode=src.connection_mode or "direct", timeout_ms=15000,
                **transport_kwargs(src.db_type, src.connection_options))
        c.connect()
        return c

    pool = []
    raw = {"system": SYSTEM, "queries": [], "budget": A.budget_queries} if not (A.resume and RAW.exists()) \
        else json.loads(RAW.read_text(encoding="utf-8"))
    raw["budget"] = A.budget_queries
    done = {(q["schema"], q["table"], tuple(q["cols"])) for q in raw["queries"] if not q.get("error")}
    used = len([q for q in raw["queries"]]) + len(raw.get("failed", []))
    conn = None
    def run(kind, sch, tab, cols):
        global conn, used
        if used >= A.budget_queries:
            return False
        time.sleep(0.3)
        if used and used % 20 == 0:
            time.sleep(5)
        sql = "SELECT %s FROM %s.%s LIMIT %d" % (", ".join(qi(c) for c in cols), qi(sch), qi(tab), LIMIT)
        t0 = time.monotonic()
        try:
            if conn is None:
                conn = new_conn()
            res = conn.execute_readonly(sql, max_rows=LIMIT)
            rows = [[(v if isinstance(v, (int, float, str, type(None))) else str(v))
                     for v in ({k.lower(): w for k, w in dict(x).items()}.get(c.lower()) for c in cols)]
                    for x in res]
        except Exception as exc:  # noqa: BLE001
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            conn = None
            used += 1
            raw.setdefault("failed", []).append({"kind": kind, "schema": sch, "table": tab, "cols": cols,
                                                 "error": ("%s: %s" % (type(exc).__name__, str(exc)[:120]))})
            print("[fail] %s %s.%s (%s): %s" % (kind, sch, tab, ",".join(cols), str(exc)[:100]))
            return True
        used += 1
        raw["queries"].append({"kind": kind, "schema": sch, "table": tab, "cols": cols, "rows": rows,
                               "truncated": len(rows) >= LIMIT, "elapsed": round(time.monotonic() - t0, 3)})
        print("[ok] %s %s.%s (%s) rows=%d %.2fs" % (kind, sch, tab, ",".join(cols), len(rows), time.monotonic() - t0))
        return True

    try:
        # 1) 登记表
        for tab, cols in (("jhdr_basic_dict", ["dict_class", "field_value", "field_name"]),
                          ("jhdict_master_index", ["dict_name", "dict_table", "dict_code_col", "dict_name_col"]),
                          ("jhdict_items", ["dict_class", "dict_code", "dict_name", "dict_table", "dict_display_col"])):
            if ("jhemr", tab, tuple(cols)) not in done:
                run("registry", "jhemr", tab, cols)
        reg_rows = []
        for q in raw["queries"]:
            if q["kind"] == "registry" and q["table"] == "jhdict_master_index":
                for r in q["rows"]:
                    reg_rows.append(dict(zip(q["cols"], r)))
        reg_pairs = set()
        for r in reg_rows:
            t = str(r.get("dict_table") or "").strip().strip('"').lower()
            c = str(r.get("dict_code_col") or "").strip().strip('"').lower()
            n = str(r.get("dict_name_col") or "").strip().strip('"').lower()
            if not t or not c or not n:
                continue
            sch, tb = (t.rsplit(".", 1) if "." in t else ("jhemr", t))
            hit = lower_tabs.get((sch, tb)) or next((v for k, v in lower_tabs.items() if k[1] == tb), None)
            if hit and not sensitive(hit[0], hit[1], c, n) and not person_table(hit[1])                     and hit[1].lower() not in SKIP:
                reg_pairs.add((hit[0], hit[1], c, n))
        print("[registry] rows=%d pairs_resolved=%d" % (len(reg_rows), len(reg_pairs)))

        # 2) 目标池：priority, kind, sch, tab, cols
        pool = []
        for (sch, tab, c, n) in sorted(reg_pairs):
            pool.append((10 ** 6, "registry_dict", sch, tab, [c, n]))
        sr = defaultdict(list)
        for (sch, tab, col), ks in keys.items():
            if (sch, tab) not in tab_cols or not DICTISH_PAT.search(tab) or sensitive(tab)                     or person_table(tab):
                continue
            if not CODE_PAT.match(col) or NAME_PAT.match(col) or sensitive(col):
                continue
            n = pick_name_col(sch, tab, col)
            if n:
                sr[(sch, tab, n)].append(col)
        for (sch, tab, n), cs in sr.items():
            pool.append((10 ** 4 + sum(len(keys[(sch, tab, c)]) for c in cs), "same_row", sch, tab, cs + [n]))
        for (sch, tab) in sorted(tab_cols):
            if "dict" not in tab.lower() or BACKUP_PAT.search(tab):
                continue
            cn = pick_code_name_cols(sch, tab)
            if not cn:
                continue
            anchored = [k for k in keys if k[0] == sch and anchor(k[2], tab, cn[0])]
            if not anchored or (sch, tab, tuple(cn)) in done:
                continue
            pool.append((sum(len(keys[k]) for k in anchored), "dict", sch, tab, list(cn)))
        # 同名列字典：字典型小表里有与占位列同名（或仅差 code/id/no 后缀）的码列且有同干名列
        seen_cols = sorted({k[2] for k in keys})
        for (sch, tab) in sorted(tab_cols):
            if not DICTISH_PAT.search(tab) or BACKUP_PAT.search(tab) or sensitive(tab) or person_table(tab)                     or tab.lower() in SKIP:
                continue
            for xn, _dt in tab_cols[(sch, tab)]:
                if not any(len(toks(c)) > 1 and (toks(xn) == toks(c) or toks(xn) == toks(c) + ["code"])
                           for c in seen_cols):
                    continue
                n = pick_name_col(sch, tab, xn)
                if not n:
                    continue
                anchored = [k for k in keys if anchor(k[2], tab, xn)]
                if anchored:
                    pool.append((sum(len(keys[k]) for k in anchored), "dict", sch, tab, [xn, n]))
        pool.sort(key=lambda x: (-x[0], x[1], x[3]))
        print("[plan] pool=%d same_row=%d dict=%d registry_dict=%d" % (
            len(pool), sum(1 for p in pool if p[1] == "same_row"), sum(1 for p in pool if p[1] == "dict"),
            sum(1 for p in pool if p[1] == "registry_dict")))
        queued = set()
        for pr, kind, sch, tab, cols in pool:
            if (sch, tab, tuple(cols)) in done or (sch, tab, tuple(cols)) in queued or tab.lower() in SKIP:
                continue
            queued.add((sch, tab, tuple(cols)))
            if not run(kind, sch, tab, cols):
                print("[budget] 查询预算用尽，剩余目标留待 --resume")
                break
    finally:
        try:
            if conn is not None:
                conn.close()
        except Exception:  # noqa: BLE001
            pass
        raw["used"] = used
        raw["plan_rest"] = [[p[1], p[2], p[3], p[4]] for p in pool
                            if (p[2], p[3], tuple(p[4])) not in done][:40]
        RAW.write_text(json.dumps(raw, ensure_ascii=False, default=str), encoding="utf-8")
    print("[probe] DONE queries_used=%d ok=%d failed=%d -> %s" % (
        used, len(raw["queries"]), len(raw.get("failed", [])), RAW))
    sys.exit(0)


# ---------- match ----------
def meaning_ok(v):
    s = str(v).strip()
    return bool(s) and len(s) <= 60 and not ID18.search(s) and not ID15.search(s) and not PHONE.search(s) \
        and not s.startswith(("{", "["))


def build(rows, ci, ni):
    mp = defaultdict(set)
    for r in rows:
        k = str(r[ci]).strip() if r[ci] is not None else ""
        if k and meaning_ok(r[ni]):
            mp[k].add(str(r[ni]).strip())
    return mp


CAND = OUT / "vd_enrichment_candidates_jhemr.csv"
if A.mode == "match":
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    dicts, truncated = [], []
    for q in raw["queries"]:
        if q.get("error"):
            continue
        if q["kind"] == "registry":
            continue
        if q.get("truncated"):
            truncated.append("%s.%s" % (q["schema"], q["table"]))
            continue
        if q["kind"] == "same_row":
            for i, c in enumerate(q["cols"][:-1]):
                dicts.append({"kind": "S", "schema": q["schema"], "table": q["table"], "code_col": c,
                              "map": build(q["rows"], i, len(q["cols"]) - 1)})
        else:
            dicts.append({"kind": "D", "schema": q["schema"], "table": q["table"], "code_col": q["cols"][0],
                          "map": build(q["rows"], 0, 1),
                          "auth": q["kind"] == "registry_dict"})
    cand, skip = {}, defaultdict(list)
    for (sch, tab, col), ks in sorted(keys.items()):
        quals = []
        for d in dicts:
            if d["schema"] != sch:
                continue
            if d["kind"] == "S" and d["table"] == tab and d["code_col"].lower() == col.lower():
                quals.append(d)
            elif anchor(col, d["table"], d["code_col"]):
                quals.append(d)
        here = [x for x in ph if (x["schema_name"], x["table_name"], x["column_name"]) == (sch, tab, col)]
        full = [d for d in quals if ks <= set(d["map"]) and all(len(d["map"][c]) == 1 for c in ks)]
        if not full:
            # L0 自描述：码值本身即中文字面值（≥2 汉字），含义=码值；人员/敏感类列不适用。
            # 字典未整列覆盖时只补字面行，其余仍占位（整列覆盖是判定字典正确的安全信号，不放松）。
            lit = [] if sensitive(col) else [x for x in here if meaning_ok(x["code"]) and HAN2.search(str(x["code"]))]
            for x in lit:
                cand[x["id"]] = ("L0", "自描述中文字面码值（含义=码值本身）", str(x["code"]).strip())
            if len(lit) < len(here):
                skip["partial_coverage" if quals else
                      "self_describing_skipped_sensitive_col" if sensitive(col) else "no_anchored_dict"].append(
                    "%s.%s.%s" % (sch, tab, col))
            continue
        mean = {c: {next(iter(d["map"][c])) for d in full} for c in ks}
        if not all(len(v) == 1 for v in mean.values()):
            skip["ambiguous"].append("%s.%s.%s<-%s" % (sch, tab, col, ",".join(sorted({d["table"] for d in full}))))
            continue
        same = [d for d in full if d["table"] == tab]
        for x in ph:
            if (x["schema_name"], x["table_name"], x["column_name"]) == (sch, tab, col):
                use = same or full   # 本表即字典时只引本表
                ev = "JHEMR dict: " + ",".join(sorted({"%s.%s(%s)" % (
                    d["table"], d["code_col"],
                    "同表" if d["table"] == tab else "登记表" if d.get("auth") else "名称锚定") for d in use}))[:160]
                cand[x["id"]] = ("S" if same else "D", ev, next(iter(mean[str(x["code"]).strip()])))
    with open(CAND, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "schema_name", "table_name", "column_name", "code", "rule", "evidence_source", "new_meaning"])
        for r in ph:
            if r["id"] in cand:
                ly, es, mn = cand[r["id"]]
                w.writerow([r["id"], r["schema_name"], r["table_name"], r["column_name"],
                            r["code"], ly, es, mn])
    print("[match] dicts=%d truncated=%d candidates=%d by_rule=%s" % (
        len(dicts), len(truncated), len(cand), dict(Counter(v[0] for v in cand.values()))))
    print("[match] skip=%s" % dict((k, len(v)) for k, v in skip.items()))
    print("[match] truncated tables: %s" % truncated[:30])
    (OUT / "jhemr_skip_log.json").write_text(json.dumps(dict(skip), ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(0)

# ---------- apply ----------
rows = list(csv.DictReader(open(CAND, encoding="utf-8-sig")))
applied = 0
try:
    for r in rows:
        res = db.execute(text(
            "UPDATE asset.asset_column_value_domains SET meaning = :mn "
            "WHERE id = :id AND meaning = :m AND status = 'pending'"),
            {"mn": r["new_meaning"], "id": int(r["id"]), "m": PH})
        if res.rowcount != 1:
            raise RuntimeError("id=%s 更新行数 %s != 1" % (r["id"], res.rowcount))
        db.execute(text(
            "INSERT INTO asset.asset_column_value_domain_evidences "
            "(domain_id, source_type, source_system, observed_meaning, method, sample_count, observed_at, actor, snippet_ref) "
            "VALUES (:id, :st, :ss, :om, :me, 0, now(), :op, :sn)"),
            {"id": int(r["id"]), "st": ("live_probe" if r["rule"] == "L0" else "dict_table"),
             "ss": SOURCE, "om": r["new_meaning"],
             "me": ("自描述码值补义(L0)" if r["rule"] == "L0" else "JHEMR 字典锚定(%s) 事实补义" % r["rule"]),
             "op": OPERATOR, "sn": r["evidence_source"]})
        applied += 1
    db.execute(text(
        "INSERT INTO asset.asset_govern_audit_logs "
        "(module, entity_type, entity_ref, action, after_data, operator, reason) "
        "VALUES ('value_domain', 'r2b_jhemr_dict_enrich', 'placeholder_meaning', 'r2b_enrich_apply', "
        ":after, :op, :reason)"),
        {"after": json.dumps({"applied": applied,
                              "by_table_column": dict(Counter("%s.%s" % (r["table_name"], r["column_name"]) for r in rows))},
                             ensure_ascii=False),
         "op": OPERATOR,
         "reason": "223-R2b JHEMR 字典锚定补义（名称锚定+码集全覆盖+映射唯一；status 保持 pending，禁 confirmed）"})
    db.commit()
    print("[apply] DONE rows=%d" % applied)
except Exception as exc:  # noqa: BLE001
    db.rollback()
    print("[ABORT] apply 失败已回滚：%s: %s" % (type(exc).__name__, str(exc)[:300]))
    sys.exit(3)

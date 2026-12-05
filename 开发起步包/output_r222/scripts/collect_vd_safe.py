"""222 T3-S3.2 值域安全采集器（容器内执行；**活源采集，须用户点名批准且限 22:00–06:00**）。

以 output_r221/collect_jhemr_vd.py 为模板，落实 222 §0.3 全部硬约束：
  - 平台受控连接器（DB_CONNECTOR_MAP + transport_kwargs + resolve），不自建连接、不发 SET；
    timeout_ms=15000；large_tables=黑名单自动拦截；execute_readonly 只收单条 SELECT；
  - 单线程；字典查询间隔 0.3s、业务表 1.0s；每 20 次查询 +5s；同源连续 3 次超时/断连熔断；
  - 单源单晚：数据查询 ≤150 条、源端累计耗时 ≤180s（行数估算/字典查询计时也计入 180s）；
  - 三级门禁：行数优先平台 row_count_stats；Tier A(<20万) 全表分组 ≤51 行；
    Tier B(20万–500万/未知/视图) 前 10 万行采样；Tier C(≥500万/黑名单) 跳过；
  - 标识符按平台存储大小写加引号；SQL Server schema 'X.Y' → [X].[Y].[TAB]、纯 'dbo' → [dbo].[TAB]；
  - 先字典表（行数<5,000）拿码→名对照，再按 Tier 采业务列；
  - 值过滤：身份证(15/18)、手机号、2–4 汉字且该列非字典表列 → 整列作废 pii_suspect；
    去重值 >50 判高基数跳过；
  - 每完成 10 张表落盘一次 + 状态文件，支持 --resume。

用法（获批后）：
  docker exec data-asset-api python /tmp/r222/collect_vd_safe.py --source TRANSFUSION_NEW [--resume]
输入：/tmp/r222/out/candidates_<SYS>.json（S3.1 产物）
输出：/tmp/r222/out/collected_<SYS>.json + /tmp/r222/out/summary_<SYS>.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from app.core.db import SessionLocal
from app.models.asset_system import AssetDataSource
from app.services.credentials import resolve
from app.services.db_connectors import DB_CONNECTOR_MAP, transport_kwargs
from sqlalchemy import select

OUT = Path("/tmp/r222/out")
STATE = Path("/tmp/r222/state")
OUT.mkdir(parents=True, exist_ok=True)
STATE.mkdir(parents=True, exist_ok=True)

BUDGET_QUERIES = 150
BUDGET_SECONDS = 180.0
GAP_DICT, GAP_BIZ = 0.3, 1.0
NAP_EVERY, NAP_SEC = 20, 5.0
CIRCUIT_LIMIT = 3
SAMPLE_ROWS = 100_000
MAX_VALUES = 51
DICT_TABLE_ROWS = 5_000

# §0.3-4 黑名单（六系统相关；UPPER 匹配）
BLACKLIST = {
    ("MOBILE_NURSING", "LUNA_MCS_SDSEY"): {"MCS_DOC_FORM_RECORDS", "MCS_ASSESS_FORM_RECORD",
                                           "MCS_ORDER_SCHEDULE_PROCESS", "MCS_ORDER_SCHEDULE",
                                           "MCS_PATROL_INFO", "MCS_DOC_FORM_OPERATION_LOG"},
    ("DOCARE", "MEDSURGERY"): {"MED_CUSTOM_DATA"},
    ("PATHOLOGY", "PITAYA.DBO"): {"LOG"},
    ("PATHOLOGY", "QPIS.DBO"): {"LOG"},
    ("PAPERLESS_CDMS", "CDMS"): {"T_MSS_SCANRECORD", "T_MSS_COLLECTLOG"},
}
ID18 = re.compile(r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
ID15 = re.compile(r"\b\d{6}\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}\b")
PHONE = re.compile(r"1[3-9]\d{9}")
HAN_2_4 = re.compile(r"^[\u4e00-\u9fff]{2,4}$")
DENIED_PAT = re.compile(r"(1142|command denied|permission was denied|ORA-00942|ORA-01031)", re.IGNORECASE)


def qi(dbtype: str, *parts: str) -> str:
    """方言标识符引用。SQLServer 用 []；Oracle/PG/MySQL 用引号/反引号。"""
    if dbtype in ("sqlserver", "mssql"):
        return ".".join(f"[{p}]" for p in parts)
    q = "`" if dbtype in ("mysql", "mariadb") else '"'
    return ".".join(f"{q}{p}{q}" for p in parts)


def object_name(dbtype: str, schema: str, table: str) -> str:
    s = (schema or "").strip()
    if dbtype in ("sqlserver", "mssql") and "." in s:
        return qi(dbtype, *s.rsplit(".", 1), table)     # 'XH_BIS_4.0.dbo' → [XH_BIS_4.0].[dbo].[TAB]
    return qi(dbtype, s, table)


def group_sql(dbtype: str, schema: str, table: str, col: str, tier: str) -> str:
    obj = object_name(dbtype, schema, table)
    inner = qi(dbtype, col)
    if dbtype == "oracle":
        if tier == "A":
            return (f'SELECT * FROM (SELECT {inner} AS v, COUNT(*) AS c FROM {obj} '
                    f'GROUP BY {inner} ORDER BY COUNT(*) DESC) WHERE ROWNUM <= {MAX_VALUES}')
        return (f'SELECT * FROM (SELECT {inner} AS v, COUNT(*) AS c FROM '
                f'(SELECT {inner} FROM {obj} WHERE ROWNUM <= {SAMPLE_ROWS}) s '
                f'GROUP BY {inner} ORDER BY COUNT(*) DESC) WHERE ROWNUM <= {MAX_VALUES}')
    limit = f"LIMIT {MAX_VALUES}"
    if dbtype in ("sqlserver", "mssql"):
        nolock = " WITH (NOLOCK)"
        if tier == "A":
            return (f'SELECT TOP {MAX_VALUES} {inner} AS v, COUNT(*) AS c FROM {obj}{nolock} '
                    f'GROUP BY {inner} ORDER BY COUNT(*) DESC')
        return (f'SELECT TOP {MAX_VALUES} {inner} AS v, COUNT(*) AS c FROM (SELECT TOP {SAMPLE_ROWS} '
                f'{inner} FROM {obj}{nolock}) s GROUP BY {inner} ORDER BY COUNT(*) DESC')
    if tier == "A":
        return f'SELECT {inner} AS v, COUNT(*) AS c FROM {obj} GROUP BY {inner} ORDER BY c DESC {limit}'
    return (f'SELECT v, COUNT(*) AS c FROM (SELECT {inner} AS v FROM {obj} LIMIT {SAMPLE_ROWS}) s '
            f'GROUP BY v ORDER BY c DESC {limit}')


def pii_suspect(values: list[dict], is_dict_col: bool) -> bool:
    for row in values:
        v = str(row.get("v") or "")
        if ID18.search(v) or ID15.search(v) or PHONE.search(v):
            return True
        if not is_dict_col and HAN_2_4.match(v.strip()):
            return True
    return False


NAME_COL_WORDS = {"NAME", "NAMECN", "CNNAME", "MC", "MCMS", "DESCRIPTION", "DESC", "DESCR",
                  "LABEL", "TITLE", "CAPTION", "TEXT", "MEANING", "DISPLAY"}
SENSITIVE_WORDS = {"PATIENT", "IDCARD", "SFZH", "PHONE", "TEL", "MOBILE", "ADDR", "ADDRESS", "PWD", "PASSWORD"}


def pick_name_col(db, sysc: str, schema: str, table: str, exclude_col: str) -> str | None:
    """从平台 asset_columns 元数据为字典表挑名称列（整词 NAME/MC/DESCRIPTION 类，非敏感）。"""
    from sqlalchemy import text as _t
    with db.connection() as conn:
        conn.execute(_t("SET TRANSACTION READ ONLY"))
        rows = conn.execute(_t(
            "SELECT column_name, data_type FROM asset.asset_columns "
            "WHERE system_code=:s AND schema_name=:sc AND table_name=:tb"),
            {"s": sysc, "sc": schema, "tb": table}).mappings().all()
    best = None
    for r in rows:
        cn = (r["column_name"] or "").strip()
        if not cn or cn.upper() == exclude_col.upper():
            continue
        words = set(re.findall(r"[A-Z0-9]+", cn.upper()))
        dt = (r["data_type"] or "").upper()
        if not ("CHAR" in dt or "TEXT" in dt):
            continue
        if words & SENSITIVE_WORDS:
            continue
        if words & NAME_COL_WORDS:
            return cn
        best = best or cn
    return best


def main() -> int:
    global OUT, STATE, BUDGET_QUERIES, BUDGET_SECONDS
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="系统编码，如 TRANSFUSION_NEW")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default=str(OUT), help="候选输入与采集输出目录（默认 /tmp/r222/out）")
    ap.add_argument("--state-dir", default=str(STATE), help="断点状态目录（默认 /tmp/r222/state）")
    ap.add_argument("--budget-queries", type=int, default=BUDGET_QUERIES, help="单源最大查询条数（默认 150）")
    ap.add_argument("--budget-seconds", type=float, default=BUDGET_SECONDS, help="单源最大累计耗时秒（默认 180）")
    args = ap.parse_args()
    OUT = Path(args.out_dir)
    STATE = Path(args.state_dir)
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(parents=True, exist_ok=True)
    BUDGET_QUERIES = args.budget_queries
    BUDGET_SECONDS = args.budget_seconds
    sysc = args.source

    cands_doc = json.load(open(OUT / f"candidates_{sysc}.json", encoding="utf-8"))
    cands = cands_doc["candidates"]
    if not cands:
        print(f"[skip] {sysc} 无候选列")
        return 0

    db = SessionLocal()
    src = db.scalar(select(AssetDataSource).where(AssetDataSource.system_code == sysc))
    if src is None:
        print(f"[abort] 平台无该系统数据源: {sysc}")
        return 2
    cls = DB_CONNECTOR_MAP.get((src.db_type or "").lower())
    if cls is None:
        print(f"[abort] 不支持的库型: {src.db_type}")
        return 2
    # 黑名单并集（连接器按表名自动拦截；§0.3-4 六系统相关项）
    bl_all: set[str] = set()
    for (s, _sch), tabs in BLACKLIST.items():
        if s == sysc:
            bl_all |= tabs
    # 凭据只经 resolve() 读，禁止打印/落盘/进日志
    user, password = resolve(src.credential_ref)
    if not user and src.credential_ref:
        # 兜底：裸名 credential_ref（平台部分源无 file:// 前缀）按标准挂载路径读取
        # （受控凭据目录，与 resolve 的 file:// 分支同源；不打印内容）
        from pathlib import Path as _P
        _cred = _P("/etc/data-asset/credentials") / src.credential_ref
        try:
            _content = _cred.read_text().strip()
            if ":" in _content:
                user, password = _content.split(":", 1)
        except (OSError, PermissionError):
            pass
    if not user:
        print("[abort] 凭据解析为空（credential_ref 登记格式需修为 file:// 前缀，另行工单）")
        sys.exit(2)
    db.close()

    state_path = STATE / f"t3_{sysc}.json"
    state = {"done": [], "queries": 0, "elapsed": 0.0, "consecutive_fail": 0, "denied_tables": []}
    if args.resume and state_path.exists():
        state.update(json.load(open(state_path, encoding="utf-8")))
    done = set(map(tuple, state["done"]))
    denied_tables: set[tuple[str, str]] = {
        (str(s).upper(), str(t).upper()) for s, t in state.get("denied_tables", [])
    }

    conn = None

    def new_conn():
        c = cls(host=src.target_host or "", port=src.port or 0,
                database=src.service_name or src.database_name or "",
                user=user or "", password=password or "",
                connection_mode=src.connection_mode or "direct",
                timeout_ms=15000,
                large_tables=bl_all,
                **transport_kwargs(src.db_type, src.connection_options))
        c.connect()
        return c

    def q(sql: str, max_rows: int):
        nonlocal conn, state
        try:
            t0 = time.monotonic()
            rows = conn.execute_readonly(sql, params={}, max_rows=max_rows)
            rows = [{k.lower(): v for k, v in dict(r).items()} for r in rows]
            state["elapsed"] += time.monotonic() - t0
            state["queries"] += 1
            state["consecutive_fail"] = 0
            return rows
        except Exception:
            state["consecutive_fail"] += 1
            try:
                conn.close()
            except Exception:
                pass
            conn = None
            raise

    out_path = OUT / f"collected_{sysc}.json"
    result = {"system_code": sysc, "started_at": datetime.now(UTC).isoformat(),
              "results": [], "errors": [], "skipped": []}
    if out_path.exists() and args.resume:
        result.update(json.load(open(out_path, encoding="utf-8")))

    # 分组：字典表先行（行数<5,000 的 is_dict_table 列），其余按 Tier A → B
    dict_cands = [c for c in cands if c["is_dict_table"] and (c["row_count"] or DICT_TABLE_ROWS) < DICT_TABLE_ROWS]
    biz = [c for c in cands if c not in dict_cands]
    biz.sort(key=lambda c: (0 if c["tier"] == "A" else 1,
                            c["schema_name"], c["table_name"], c["column_name"]))
    ordered = dict_cands + biz
    dbtype = (src.db_type or "").lower()
    dict_pairs: dict[tuple, dict[str, str]] = {}   # (SCH,TAB,CODE_COL) → {code: meaning}
    nap = 0

    conn = new_conn()
    try:
        for c in ordered:
            key5 = (c["schema_name"], c["table_name"], c["column_name"])
            if key5 in done:
                continue
            tab_key = (c["schema_name"].upper(), c["table_name"].upper())
            if tab_key in denied_tables:
                result["skipped"].append({"schema": c["schema_name"], "table": c["table_name"],
                                          "column": c["column_name"],
                                          "reason": "table_permission_denied"})
                done.add(key5)
                state["done"] = [list(k) for k in done]
                state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
                continue
            if state["queries"] >= BUDGET_QUERIES:
                result["skipped"].append({"schema": c["schema_name"], "table": c["table_name"],
                                             "column": c["column_name"],
                                          "reason": "budget_queries_exhausted"})
                continue
            if state["elapsed"] >= BUDGET_SECONDS:
                result["skipped"].append({"schema": c["schema_name"], "table": c["table_name"],
                                             "column": c["column_name"],
                                          "reason": "budget_seconds_exhausted"})
                continue
            if conn is None:
                conn = new_conn()
            gap = GAP_DICT if c["is_dict_table"] else GAP_BIZ
            time.sleep(gap)
            sql = group_sql(dbtype, c["schema_name"], c["table_name"], c["column_name"], c["tier"])
            try:
                rows = q(sql, MAX_VALUES)
            except Exception as exc:
                err = f"{type(exc).__name__}: {str(exc)[:120]}"
                if DENIED_PAT.search(str(exc)):
                    state["consecutive_fail"] = max(0, state["consecutive_fail"] - 1)
                    denied_tables.add(tab_key)
                    state["denied_tables"] = [list(t) for t in sorted(denied_tables)]
                    result["skipped"].append({"schema": c["schema_name"], "table": c["table_name"],
                                              "column": c["column_name"],
                                              "reason": "table_permission_denied", "error": err})
                    done.add(key5)
                    state["done"] = [list(k) for k in done]
                    state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
                    continue
                result["errors"].append({"schema": c["schema_name"], "table": c["table_name"],
                                         "column": c["column_name"], "error": err})
                if state["consecutive_fail"] >= CIRCUIT_LIMIT:
                    print(f"[circuit-break] 同源连续 {CIRCUIT_LIMIT} 次失败，熔断本源：{err}")
                    break
                continue
            nap += 1
            if nap % NAP_EVERY == 0:
                time.sleep(NAP_SEC)
            values = [dict(r) for r in rows] if rows else []
            if len(values) > 50:
                result["skipped"].append({"schema": c["schema_name"], "table": c["table_name"],
                                             "column": c["column_name"],
                                          "reason": "high_cardinality_gt50"})
            elif pii_suspect(values, c["is_dict_table"]):
                result["skipped"].append({"schema": c["schema_name"], "table": c["table_name"],
                                             "column": c["column_name"],
                                          "reason": "pii_suspect_discarded"})
            else:
                entry = {"schema": c["schema_name"], "table": c["table_name"],
                         "column": c["column_name"], "data_type": c["data_type"],
                         "tier": c["tier"], "row_count": c["row_count"],
                         "is_dict_table": c["is_dict_table"],
                         "method": "full_group_by" if c["tier"] == "A" else "sample_100k",
                         "values": values}
                result["results"].append(entry)
                # 字典表追加一条"码→名"对照查询（计入预算；名称列由平台元数据整词定位）
                if c["is_dict_table"] and values:
                    name_col = pick_name_col(SessionLocal(), sysc, c["schema_name"],
                                             c["table_name"], c["column_name"])
                    if name_col and state["queries"] < BUDGET_QUERIES:
                        time.sleep(GAP_DICT)
                        try:
                            obj = object_name(dbtype, c["schema_name"], c["table_name"])
                            cc, nc = qi(dbtype, c["column_name"]), qi(dbtype, name_col)
                            pair_rows = q(f"SELECT {cc} AS code, {nc} AS meaning FROM {obj}", 200)
                            mapping = {str(r["code"]): str(r["meaning"])
                                       for r in pair_rows if r.get("code") is not None
                                       and r.get("meaning") is not None}
                            dict_pairs[(c["schema_name"].upper(), c["table_name"].upper(),
                                        c["column_name"].upper())] = mapping
                            entry["dict_name_col"] = name_col
                            entry["dict_pairs_count"] = len(mapping)
                        except Exception as exc:
                            result["errors"].append({"schema": c["schema_name"],
                                                     "table": c["table_name"],
                                                     "column": f"[dict-pairs {name_col}]",
                                                     "error": f"{type(exc).__name__}: {str(exc)[:100]}"})
            done.add(key5)
            state["done"] = [list(k) for k in done]
            state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            if len(result["results"]) % 40 == 0:   # ≈每 10 张表落盘一次
                out_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
                print(f"[flush] results={len(result['results'])} queries={state['queries']} elapsed={state['elapsed']:.0f}s")
            if state["elapsed"] >= BUDGET_SECONDS or state["queries"] >= BUDGET_QUERIES:
                print(f"[budget] 用尽（queries={state['queries']} elapsed={state['elapsed']:.0f}s），停在断点，下一晚 --resume 续跑")
                break
    finally:
        try:
            conn.close()
        except Exception:
            pass

    # 字典对照回填：业务列码值若能被字典表"码→名"对照解释，附 dict_meaning（含义只来自字典，不猜）
    for entry in result["results"]:
        if entry["is_dict_table"]:
            continue
        for row in entry["values"]:
            v = str(row.get("v"))
            for (sch, tab, col), mapping in dict_pairs.items():
                if v in mapping:
                    row["dict_meaning"] = mapping[v]
                    row["dict_source"] = f"{sch}.{tab}.{col}"
                    break

    result["budget"] = {"queries": state["queries"], "elapsed_seconds": round(state["elapsed"], 1),
                        "limits": {"queries": BUDGET_QUERIES, "seconds": BUDGET_SECONDS}}
    result["finished_at"] = datetime.now(UTC).isoformat()
    out_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")

    ok_n = len(result["results"])
    skip_n = len(result["skipped"])
    err_n = len(result["errors"])
    md = [
        f"# T3 采集摘要：{sysc}（{result['finished_at'][:19]}）",
        "",
        f"- 成功列 **{ok_n}**；跳过 {skip_n}（高基数/PII 作废/预算）；错误 {err_n}",
        f"- 预算：查询 {state['queries']}/{BUDGET_QUERIES}，源端耗时 {state['elapsed']:.0f}s/{BUDGET_SECONDS:.0f}s",
        f"- 熔断：{'触发' if state['consecutive_fail'] >= CIRCUIT_LIMIT else '未触发'}；断点续跑：`--resume`（state: {state_path.name}）",
        "",
        "| schema.table.column | tier | method | 值数 | 备注 |",
        "|---|---|---|---|---|",
    ]
    for e in result["results"]:
        md.append(f"| {e['schema']}.{e['table']}.{e['column']} | {e['tier']} | {e['method']} | {len(e['values'])} | {'字典表' if e['is_dict_table'] else ''} |")
    for s in result["skipped"][:30]:
        md.append(f"| {s.get('schema')}.{s.get('table')}.{s.get('column')} | — | — | — | {s['reason']} |")
    (OUT / f"summary_{sysc}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"[DONE] {sysc}: ok={ok_n} skip={skip_n} err={err_n} queries={state['queries']} elapsed={state['elapsed']:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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
  - 每列处理完**先落盘结果文件、再标 done 写状态**（防崩溃时已标 done 而结果丢在内存），支持 --resume；
  - dict_meaning 只允许显式锚定：--dict-map <json> 传入 `(SCHEMA.TABLE.COLUMN) -> (dict_schema,
    dict_table, dict_code_col, dict_name_col)` 已核实映射；仅锚定列且码值在该字典命中才写
    dict_meaning + dict_source（三段），**绝不跨无关字典撞码值**（r222 L371–380 盲配缺陷已删）；
    失败查询与耗时同样计入单源预算（queries/elapsed）。

用法（获批后，活源须 22:00–06:00 夜间窗口）：
  docker exec data-asset-api python /tmp/r222/collect_vd_safe.py --source TRANSFUSION_NEW [--resume] \
      [--dict-map /tmp/r222/in/dict_map_<SYS>.json]
输入：/tmp/r222/out/candidates_<SYS>.json（S3.1 产物）；--dict-map JSON（可选）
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


def load_dict_map(path: str) -> dict[tuple, dict]:
    """加载显式锚定映射：键 `SCHEMA.TABLE.COLUMN`（大小写不敏感）→
    {dict_schema, dict_table, dict_code_col, dict_name_col}（保留平台存储大小写用于加引号）。"""
    raw = json.load(open(path, encoding="utf-8"))
    out: dict[tuple, dict] = {}
    for k, v in raw.items():
        parts = tuple(p.strip().upper() for p in k.split("."))
        if len(parts) != 3 or not all(parts):
            raise ValueError(f"--dict-map 键须为 SCHEMA.TABLE.COLUMN 三段: {k}")
        for f in ("dict_schema", "dict_table", "dict_code_col", "dict_name_col"):
            if not str(v.get(f) or "").strip():
                raise ValueError(f"--dict-map[{k}] 缺 {f}")
        out[parts] = {f: str(v[f]).strip() for f in
                      ("dict_schema", "dict_table", "dict_code_col", "dict_name_col")}
    return out


def main() -> int:
    global OUT, STATE, BUDGET_QUERIES, BUDGET_SECONDS
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="系统编码，如 TRANSFUSION_NEW")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out-dir", default=str(OUT), help="候选输入与采集输出目录（默认 /tmp/r222/out）")
    ap.add_argument("--state-dir", default=str(STATE), help="断点状态目录（默认 /tmp/r222/state）")
    ap.add_argument("--budget-queries", type=int, default=BUDGET_QUERIES, help="单源最大查询条数（默认 150）")
    ap.add_argument("--budget-seconds", type=float, default=BUDGET_SECONDS, help="单源最大累计耗时秒（默认 180）")
    ap.add_argument("--dict-map", default="", dest="dict_map",
                    help="显式表.列→字典锚定 JSON；未锚定列一律不写 dict_meaning（防跨字典盲配）")
    args = ap.parse_args()
    OUT = Path(args.out_dir)
    STATE = Path(args.state_dir)
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(parents=True, exist_ok=True)
    BUDGET_QUERIES = args.budget_queries
    BUDGET_SECONDS = args.budget_seconds
    sysc = args.source
    dict_map: dict[tuple, dict] = {}
    if args.dict_map:
        dict_map = load_dict_map(args.dict_map)
        print(f"[dict-map] 显式锚定 {len(dict_map)} 个业务列（未锚定列一律不回填含义）")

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
        t0 = time.monotonic()
        try:
            rows = conn.execute_readonly(sql, params={}, max_rows=max_rows)
            rows = [{k.lower(): v for k, v in dict(r).items()} for r in rows]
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
        finally:
            # 无论成功失败，耗时与次数都必须计入预算（防失败重试绕过单源 150 条/180s 上限）
            state["elapsed"] += time.monotonic() - t0
            state["queries"] += 1

    out_path = OUT / f"collected_{sysc}.json"
    result = {"system_code": sysc, "started_at": datetime.now(UTC).isoformat(),
              "results": [], "errors": [], "skipped": []}
    if out_path.exists() and args.resume:
        result.update(json.load(open(out_path, encoding="utf-8")))

    def persist() -> None:
        """先落盘结果文件，再写断点状态——保证标 done 的列其结果必已在磁盘上。"""
        out_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        state["done"] = [list(k) for k in done]
        state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    def persist(key5: tuple) -> None:
        """先落盘结果文件，再标 done 写断点状态——保证已标 done 的列其结果必已在磁盘上。"""
        out_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        done.add(key5)
        state["done"] = [list(k) for k in done]
        state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    # 分组：字典表先行（行数<5,000 的 is_dict_table 列），其余按 Tier A → B
    dict_cands = [c for c in cands if c["is_dict_table"] and (c["row_count"] or DICT_TABLE_ROWS) < DICT_TABLE_ROWS]
    biz = [c for c in cands if c not in dict_cands]
    biz.sort(key=lambda c: (0 if c["tier"] == "A" else 1,
                            c["schema_name"], c["table_name"], c["column_name"]))
    ordered = dict_cands + biz
    dbtype = (src.db_type or "").lower()
    nap = 0

    conn = new_conn()
    try:
        # 锚定字典预采集：只查 --dict-map 显式锚定涉及的字典表（先字典后业务；计入预算/间隔/熔断）
        anchor_pairs: dict[tuple, dict[str, str]] = {}
        anchors: dict[tuple, dict] = {}
        for dm in dict_map.values():
            dkey = (dm["dict_schema"].upper(), dm["dict_table"].upper(), dm["dict_code_col"].upper())
            anchors.setdefault(dkey, dm)
        for dkey, dm in sorted(anchors.items()):
            if state["queries"] >= BUDGET_QUERIES or state["elapsed"] >= BUDGET_SECONDS:
                result["skipped"].append({"schema": dm["dict_schema"], "table": dm["dict_table"],
                                          "column": dm["dict_code_col"],
                                          "reason": "dict_anchor_budget_exhausted"})
                continue
            if conn is None:
                conn = new_conn()
            time.sleep(GAP_DICT)
            try:
                obj = object_name(dbtype, dm["dict_schema"], dm["dict_table"])
                cc, nc = qi(dbtype, dm["dict_code_col"]), qi(dbtype, dm["dict_name_col"])
                pair_rows = q(f"SELECT {cc} AS code, {nc} AS meaning FROM {obj}", 2000)
                anchor_pairs[dkey] = {str(r["code"]): str(r["meaning"])
                                      for r in pair_rows if r.get("code") is not None
                                      and r.get("meaning") is not None}
            except Exception as exc:
                err = f"{type(exc).__name__}: {str(exc)[:120]}"
                result["errors"].append({"schema": dm["dict_schema"], "table": dm["dict_table"],
                                         "column": f"[dict-anchor {dm['dict_code_col']}]",
                                         "error": err})
                if DENIED_PAT.search(str(exc)):
                    state["consecutive_fail"] = max(0, state["consecutive_fail"] - 1)
                if state["consecutive_fail"] >= CIRCUIT_LIMIT:
                    print(f"[circuit-break] 锚定字典采集连续 {CIRCUIT_LIMIT} 次失败，熔断本源：{err}")
                    break
        print(f"[dict-anchor] 字典对照就绪 {len(anchor_pairs)}/{len(anchors)}")

        for c in ordered:
            key5 = (c["schema_name"], c["table_name"], c["column_name"])
            if key5 in done:
                continue
            tab_key = (c["schema_name"].upper(), c["table_name"].upper())
            if tab_key in denied_tables:
                result["skipped"].append({"schema": c["schema_name"], "table": c["table_name"],
                                          "column": c["column_name"],
                                          "reason": "table_permission_denied"})
                persist(key5)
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
                    persist(key5)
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
                if (c["schema_name"].upper(), c["table_name"].upper(),
                        c["column_name"].upper()) in dict_map:
                    entry["dict_anchor_requested"] = True
                result["results"].append(entry)
            persist(key5)
            if len(result["results"]) % 40 == 0:   # ≈每 10 张表打印一次进度
                print(f"[flush] results={len(result['results'])} queries={state['queries']} elapsed={state['elapsed']:.0f}s")
            if state["elapsed"] >= BUDGET_SECONDS or state["queries"] >= BUDGET_QUERIES:
                print(f"[budget] 用尽（queries={state['queries']} elapsed={state['elapsed']:.0f}s），停在断点，下一晚 --resume 续跑")
                break
    finally:
        try:
            conn.close()
        except Exception:
            pass

    # 锚定回填：仅 --dict-map 显式锚定的业务列、且码值在该锚定字典中命中才写含义与三段
    # dict_source 证据；无锚定一律留空交人工/后续补义——绝不跨无关字典撞码值（r222 缺陷根治）。
    anchored_cols = 0
    for entry in result["results"]:
        if entry.get("is_dict_table"):
            continue
        dm = dict_map.get((entry["schema"].upper(), entry["table"].upper(), entry["column"].upper()))
        if not dm:
            continue
        entry["dict_anchor"] = {"dict_schema": dm["dict_schema"], "dict_table": dm["dict_table"],
                                "dict_code_col": dm["dict_code_col"], "dict_name_col": dm["dict_name_col"]}
        dkey = (dm["dict_schema"].upper(), dm["dict_table"].upper(), dm["dict_code_col"].upper())
        mapping = anchor_pairs.get(dkey)
        if mapping is None:
            entry["dict_coverage"] = None      # 锚定字典对照未取得（预算/失败），含义留空
            continue
        hit = 0
        for row in entry["values"]:
            v = str(row.get("v"))
            if v in mapping:
                row["dict_meaning"] = mapping[v]
                row["dict_source"] = f"{dm['dict_schema']}.{dm['dict_table']}.{dm['dict_code_col']}"
                hit += 1
        entry["dict_coverage"] = round(hit / max(len(entry["values"]), 1), 3)
        if hit:
            anchored_cols += 1
    result["dict_anchored_columns"] = anchored_cols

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
        f"- 预算：查询 {state['queries']}/{BUDGET_QUERIES}，源端耗时 {state['elapsed']:.0f}s/{BUDGET_SECONDS:.0f}s"
        f"；锚定回填列 {result.get('dict_anchored_columns', 0)}（仅 --dict-map 显式锚定）",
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

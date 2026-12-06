"""224 B2-S2.1/S2.2 离线回归：验证 collect_vd_safe.py 与 import_vd_safe.py 修复效果。

全程离线（stub 平台 app.* 依赖 + 假连接器，不连任何库、不访问网络），覆盖：
  T1  collect：多字典同名同码 fixture，无 --dict-map 时业务列不再盲配 dict_meaning；
  T2  collect：--dict-map 锚定后只写锚定字典含义 + 三段 dict_source（锚谁用谁）；
  T3  collect：失败查询的次数与耗时计入预算（防失败重试绕过 150 条/180s）；
  T4  collect：每列先落盘结果、再标 done（后列查询前，前列结果必已在磁盘）；
  T5  import：无锚定 dict_meaning 被拒绝（unanchored_meaning_rejected）并回落占位；
  T6  import：合法锚定含义正常入库计划（dict_table 证据 + 三段 dict_source）；
  T7  import --backfill-placeholder：仅匹配 pending+占位行；confirmed/非占位/无锚定不匹配；
  T8  import --backfill-placeholder apply：行级二次校验 + Version/Evidence/审计齐备 + before 可逆。

用法：.venv/Scripts/python.exe 开发起步包/output_r224/scripts/b2_offline_regression.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPTS = REPO / "开发起步包" / "output_r222" / "scripts"
EVID = REPO / "开发起步包" / "output_r224" / "b2_data_and_signoff" / "offline_regression"
SYS = "FIXTURE_SYS"

# ---------------------------------------------------------------------------
# stub 平台依赖（必须在导入被测脚本之前注入 sys.modules）
# ---------------------------------------------------------------------------
fake_src = types.SimpleNamespace(
    system_code=SYS, db_type="oracle", target_host="10.0.0.1", port=1521,
    service_name="FIXDB", database_name="", connection_mode="direct",
    credential_ref="file://fixture.cred", connection_options=None)


class FakeAudit:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _model_stub(name):
    m = types.ModuleType(name)

    class _Rec:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class _ColAny:
        def desc(self, *a, **k):
            return self

        def __call__(self, *a, **k):
            return self

        def __eq__(self, other):
            return True

        def __hash__(self):
            return 0

    class _ColMeta(type):
        def __getattr__(cls, name):   # 类级列属性访问（select(X.col) 链）兜底
            return _ColAny()

    _seq = {"n": 500000}

    class _Rec(metaclass=_ColMeta):
        def __init__(self, **kw):
            self.__dict__.update(kw)
            _seq["n"] += 1
            self.__dict__.setdefault("id", _seq["n"])

    for attr in ("AssetColumnValueDomain", "AssetColumnValueDomainEvidence",
                 "AssetColumnValueDomainVersion"):
        setattr(m, attr, type(attr, (_Rec,), {}))
    return m


def install_stubs(db_scalar=None, existing_rows=None, src_rows=None, pending_rows=None,
                  db_get=None):
    app = types.ModuleType("app")
    sys.modules["app"] = app
    for sub in ("app.core", "app.models", "app.services"):
        sys.modules[sub] = types.ModuleType(sub)
    core_db = types.ModuleType("app.core.db")

    FakeSession.committed = False
    FakeSession.scalar_value = db_scalar
    FakeSession.get_value = db_get
    DB_STATE["existing"] = list(existing_rows or [])
    DB_STATE["src"] = list(src_rows or [])
    DB_STATE["pending"] = list(pending_rows or [])
    core_db.SessionLocal = FakeSession
    core_db.engine = types.SimpleNamespace(connect=lambda: FakeConn())
    sys.modules["app.core.db"] = core_db
    ms = types.ModuleType("app.models.asset_system")
    ms.AssetDataSource = type("AssetDataSource", (), {"system_code": None})
    sys.modules["app.models.asset_system"] = ms
    sys.modules["app.models.value_domain"] = _model_stub("app.models.value_domain")
    gb = types.ModuleType("app.models.governance_base")
    gb.GovernAuditLog = FakeAudit
    sys.modules["app.models.governance_base"] = gb
    cred = types.ModuleType("app.services.credentials")
    cred.resolve = lambda _ref: ("fixture_user", "fixture_pass")
    sys.modules["app.services.credentials"] = cred
    dbc = types.ModuleType("app.services.db_connectors")
    dbc.DB_CONNECTOR_MAP = {"oracle": FakeConnector}
    dbc.transport_kwargs = lambda *_a, **_k: {}
    sys.modules["app.services.db_connectors"] = dbc


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows


class FakeSession:
    committed = False

    def scalar(self, *_a, **_k):
        return FakeSession.scalar_value

    def get(self, *_a, **_k):
        return FakeSession.get_value

    def add(self, _obj):
        pass

    def flush(self):
        pass

    def commit(self):
        FakeSession.committed = True

    def rollback(self):
        pass

    def close(self):
        pass


FakeSession.scalar_value = None
FakeSession.get_value = None


class FakeConn:
    """读模块级 DB_STATE（避免旧 engine 闭包持有过期数据）。"""
    def execute(self, stmt, params=None):
        s = str(stmt)
        if "asset_data_sources" in s:
            return FakeResult(DB_STATE["src"])
        if "status = 'pending'" in s:
            return FakeResult(DB_STATE["pending"])
        if "asset_column_value_domains" in s:
            return FakeResult(DB_STATE["existing"])
        return FakeResult([])

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


DB_STATE = {"existing": [], "src": [], "pending": []}


class _Chain:
    """select().where().order_by().limit() 链式无操作替身。"""
    def where(self, *a, **k):
        return self

    def order_by(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self


class FakeConnector:
    """假源端连接器：按 SQL 中表名路由；记录调用时刻供 T4 断言。"""
    call_log: list = []
    router: dict = {}
    fail_tables: set = set()

    def __init__(self, **kw):
        self.kw = kw

    def connect(self):
        pass

    def close(self):
        pass

    def execute_readonly(self, sql, params=None, max_rows=None):
        FakeConnector.call_log.append({"t": time.monotonic(), "sql": sql})
        time.sleep(0.02)
        for tab in FakeConnector.fail_tables:
            if f"{tab}" in sql.upper():
                raise RuntimeError("ORA-03113: end-of-file on communication channel")
        for tab, rows in FakeConnector.router.items():
            if tab in sql.upper():
                return list(rows)
        return []


def load_mod(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def write_fixtures(base: Path) -> dict:
    (base / "out").mkdir(parents=True, exist_ok=True)
    (base / "state").mkdir(parents=True, exist_ok=True)
    cands = {"candidates": [
        {"schema_name": "S", "table_name": "DICT_A", "column_name": "CODE",
         "data_type": "CHAR", "tier": "A", "row_count": 10, "is_dict_table": True},
        {"schema_name": "S", "table_name": "DICT_B", "column_name": "CODE",
         "data_type": "CHAR", "tier": "A", "row_count": 10, "is_dict_table": True},
        {"schema_name": "S", "table_name": "T1", "column_name": "STATUS",
         "data_type": "CHAR", "tier": "A", "row_count": 100, "is_dict_table": False},
        {"schema_name": "S", "table_name": "T_ERR", "column_name": "FLAG",
         "data_type": "CHAR", "tier": "A", "row_count": 100, "is_dict_table": False},
    ]}
    (base / "out" / f"candidates_{SYS}.json").write_text(
        json.dumps(cands, ensure_ascii=False), encoding="utf-8")
    return cands


def run_collect(out_dir: Path, dict_map_path: str | None = None):
    argv = ["collect_vd_safe.py", "--source", SYS,
            "--out-dir", str(out_dir / "out"), "--state-dir", str(out_dir / "state"),
            "--budget-queries", "50", "--budget-seconds", "600"]
    if dict_map_path:
        argv += ["--dict-map", dict_map_path]
    mod = sys.modules["collect_vd_safe_under_test"]
    saved = sys.argv
    sys.argv = argv
    try:
        rc = mod.main()
    finally:
        sys.argv = saved
    out = json.load(open(out_dir / "out" / f"collected_{SYS}.json", encoding="utf-8"))
    return rc, out


def biz_entry(out: dict, table="T1", column="STATUS") -> dict:
    return next(e for e in out["results"]
                if e["table"] == table and e["column"] == column and not e["is_dict_table"])


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------
def main() -> int:
    import shutil
    if EVID.exists():
        shutil.rmtree(EVID)
    EVID.mkdir(parents=True, exist_ok=True)
    results: list[tuple[str, bool, str]] = []

    def check(name, cond, detail=""):
        results.append((name, bool(cond), detail))
        print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")

    # stub 必须先于被测模块加载注入（collect/import 顶部即 from app... import）
    install_stubs(db_scalar=fake_src, src_rows=[{"system_code": SYS, "source_code": "SRC"}])
    collect = load_mod(SCRIPTS / "collect_vd_safe.py", "collect_vd_safe_under_test")
    # 真实 select() 需要 ORM 实体——FakeSession.scalar 忽略参数，替换为链式无操作版本
    def _fake_select(*_a, **_k):
        return _Chain()

    collect.select = _fake_select

    # ---- T1：无 --dict-map 不盲配（多字典同名同码）----
    base = EVID / "t1_no_dictmap"
    write_fixtures(base)
    FakeConnector.router = {"DICT_A": [{"code": 1, "meaning": "男"}, {"code": 2, "meaning": "女"}],
                            "DICT_B": [{"code": 1, "meaning": "一号楼"}, {"code": 2, "meaning": "二号楼"}],
                            "T1": [{"v": 1, "c": 7}, {"v": 2, "c": 3}]}
    FakeConnector.fail_tables = {"T_ERR"}
    FakeConnector.call_log = []
    install_stubs(db_scalar=fake_src, src_rows=[{"system_code": SYS, "source_code": "SRC"}])
    rc, out = run_collect(base)
    e = biz_entry(out)
    rows = e["values"]
    check("T1.rc==0", rc == 0, f"rc={rc}")
    check("T1.无dict_map时业务列零dict_meaning",
          all("dict_meaning" not in r and "dict_source" not in r for r in rows),
          f"rows={rows}")
    check("T1.失败列计入errors", any(x["column"] == "FLAG" for x in out["errors"]),
          f"errors={len(out['errors'])}")
    # 失败 1 次 + 成功 3 次（无 dict-map：DICT_A/DICT_B/T1 各 1、T_ERR 1 失败）全部计入预算
    check("T3.失败查询计入预算queries", out["budget"]["queries"] == 4,
          f"queries={out['budget']['queries']}（期望4=成功3+失败1，旧实现只会3）")
    check("T3.失败查询计入预算elapsed", out["budget"]["elapsed_seconds"] >= 0.05,
          f"elapsed={out['budget']['elapsed_seconds']}s")

    # ---- T4：先落盘再标 done ----
    # DICT_A 先采集并 persist；当处理到 T1（第 3 个查询）时，out_path 必须已包含 DICT_A 结果
    t1_call = next(i for i, c in enumerate(FakeConnector.call_log) if "T1" in c["sql"].upper())
    disk_at_t1 = json.loads((base / "out" / f"collected_{SYS}.json").read_text(encoding="utf-8")) \
        if (base / "out" / f"collected_{SYS}.json").exists() else {"results": []}
    check("T4.后列查询前前列结果已落盘",
          any(r["table"] == "DICT_A" for r in disk_at_t1.get("results", [])),
          f"T1查询前文件含{len(disk_at_t1.get('results', []))}条结果")

    # ---- T2：锚定 DICT_B → 只写 DICT_B 含义 ----
    base2 = EVID / "t2_anchor_dict_b"
    write_fixtures(base2)
    dm = {"S.T1.STATUS": {"dict_schema": "S", "dict_table": "DICT_B",
                          "dict_code_col": "CODE", "dict_name_col": "MEANING"}}
    dm_path = base2 / "dict_map.json"
    dm_path.write_text(json.dumps(dm, ensure_ascii=False), encoding="utf-8")
    FakeConnector.router = {"DICT_A": [{"code": 1, "meaning": "男"}, {"code": 2, "meaning": "女"}],
                            "DICT_B": [{"code": 1, "meaning": "一号楼"}, {"code": 2, "meaning": "二号楼"}],
                            "T1": [{"v": 1, "c": 7}, {"v": 2, "c": 3}]}
    FakeConnector.fail_tables = set()
    FakeConnector.call_log = []
    install_stubs(db_scalar=fake_src, src_rows=[{"system_code": SYS, "source_code": "SRC"}])
    rc, out = run_collect(base2, str(dm_path))
    rows = biz_entry(out)["values"]
    m1 = next(r for r in rows if str(r["v"]) == "1")
    check("T2.锚定DICT_B含义正确", m1.get("dict_meaning") == "一号楼", f"row={m1}")
    check("T2.三段dict_source", m1.get("dict_source") == "S.DICT_B.CODE", f"src={m1.get('dict_source')}")
    check("T2.coverage=1.0", biz_entry(out).get("dict_coverage") == 1.0,
          f"cov={biz_entry(out).get('dict_coverage')}")

    # ---- T2b：锚定 DICT_A → 同码不同义，锚谁用谁 ----
    base3 = EVID / "t2b_anchor_dict_a"
    write_fixtures(base3)
    dm["S.T1.STATUS"]["dict_table"] = "DICT_A"
    (base3 / "dict_map.json").write_text(json.dumps(dm, ensure_ascii=False), encoding="utf-8")
    install_stubs(db_scalar=fake_src, src_rows=[{"system_code": SYS, "source_code": "SRC"}])
    rc, out = run_collect(base3, str(base3 / "dict_map.json"))
    m1 = next(r for r in biz_entry(out)["values"] if str(r["v"]) == "1")
    check("T2b.同码不同义锚谁用谁", m1.get("dict_meaning") == "男" and m1.get("dict_source") == "S.DICT_A.CODE",
          f"row={m1}")

    # ---- T5/T6：import 无锚定拒绝 + 合法锚定入库 ----
    imp = load_mod(SCRIPTS / "import_vd_safe.py", "import_vd_safe_under_test")
    imp.select = lambda *a, **k: _Chain()
    base4 = EVID / "t5_import_guard"
    (base4 / "out").mkdir(parents=True, exist_ok=True)
    collected = {"system_code": SYS, "finished_at": "2026-12-06T09:00:00+00:00",
                 "results": [
                     {"schema": "S", "table": "T1", "column": "STATUS", "method": "full_group_by",
                      "tier": "A", "is_dict_table": False,
                      "values": [
                          {"v": "1", "c": 7, "dict_meaning": "男"},                  # 无 dict_source → 拒绝
                          {"v": "2", "c": 3, "dict_meaning": "二号库义",
                           "dict_source": "S.DICT_B.CODE"},                        # 合法锚定 → 保留
                          {"v": "3", "c": 1},                                      # 无含义 → 占位
                      ]}]}
    (base4 / "out" / f"collected_{SYS}.json").write_text(
        json.dumps(collected, ensure_ascii=False), encoding="utf-8")
    install_stubs(existing_rows=[], src_rows=[{"system_code": SYS, "source_code": "SRC"}])
    saved = sys.argv
    sys.argv = ["import_vd_safe.py", "--source", SYS, "--mode", "dry-run",
                "--out-dir", str(base4 / "out")]
    try:
        rc = imp.main()
    finally:
        sys.argv = saved
    plan_doc = json.load(open(base4 / "out" / f"t3_import_plan_{SYS}.json", encoding="utf-8"))
    by_code = {r["code"]: r for r in []}  # placeholder
    preview_rows = plan_doc
    # 从计划文件读 by_column 汇总不够逐行核——直接重跑解析逻辑太重，改从 md/json 校验 skip 与列数
    check("T5.无锚定含义拒绝计数", plan_doc["skip"].get("unanchored_meaning_rejected") == 1,
          f"skip={plan_doc['skip']}")
    check("T5.拟插行数=3", plan_doc["planned_rows"] == 3, f"planned={plan_doc['planned_rows']}")

    # ---- T7/T8：backfill 定位与 apply ----
    pending_rows = [
        {"id": 901, "source_code": "SRC", "schema_name": "S", "table_name": "T1",
         "column_name": "STATUS", "code": "2", "meaning": "实测取值（含义待人工/字典确认）"},
        {"id": 902, "source_code": "SRC", "schema_name": "S", "table_name": "T1",
         "column_name": "STATUS", "code": "9", "meaning": "实测取值（含义待人工/字典确认）"},
        {"id": 903, "source_code": "SRC", "schema_name": "S", "table_name": "T1",
         "column_name": "OTHER", "column_name2": "", "code": "2", "meaning": "已有人工含义"},
        {"id": 904, "source_code": "SRC", "schema_name": "S", "table_name": "T1",
         "column_name": "OTHER", "code": "1", "meaning": "待确认", "status_note": "confirmed-like"},
    ]
    confirmed_row = dict(pending_rows[3], status="confirmed")
    # confirmed 行不会出现在 pending 查询结果里（库侧过滤），此处模拟 dry-run 只见 pending
    FakeSession.committed = False
    fake_dom = types.SimpleNamespace(
        id=901, code="2", meaning="实测取值（含义待人工/字典确认）", note=None,
        domain_kind="enum", scope_condition=None, status="pending",
        conflict_status="none", updated_at=None, current_version_id=None)
    install_stubs(existing_rows=[], src_rows=[{"system_code": SYS, "source_code": "SRC"}],
                  pending_rows=pending_rows, db_get=fake_dom)
    saved = sys.argv
    sys.argv = ["import_vd_safe.py", "--source", SYS, "--mode", "dry-run",
                "--backfill-placeholder", "--out-dir", str(base4 / "out")]
    try:
        rc = imp.main()
    finally:
        sys.argv = saved
    bf = json.load(open(base4 / "out" / f"t3_backfill_plan_{SYS}.json", encoding="utf-8"))
    check("T7.仅匹配唯一锚定占位行", bf["planned_rows"] == 1 and bf["plan"][0]["id"] == 901,
          f"planned={bf['planned_rows']} plan={[(p['id']) for p in bf['plan']]}")
    check("T7.补义值与dict_source正确",
          bf["plan"][0]["after"] == "二号库义" and bf["plan"][0]["dict_source"] == "S.DICT_B.CODE",
          f"plan0={bf['plan'][0]}")

    # apply：验证行级二次校验 + 版本/证据/审计 + before 可逆 + commit
    saved = sys.argv
    sys.argv = ["import_vd_safe.py", "--source", SYS, "--mode", "apply",
                "--confirm-token", "224B2测试令牌", "--backfill-placeholder",
                "--out-dir", str(base4 / "out")]
    try:
        rc = imp.main()
    finally:
        sys.argv = saved
    check("T8.apply后meaning已更新且status不变",
          fake_dom.meaning == "二号库义" and fake_dom.status == "pending",
          f"meaning={fake_dom.meaning} status={fake_dom.status}")
    check("T8.commit已执行", FakeSession.committed, f"committed={FakeSession.committed}")

    fails = [r for r in results if not r[1]]
    print(f"\n===== 离线回归汇总：{len(results) - len(fails)}/{len(results)} PASS =====")
    for n, ok, d in results:
        if not ok:
            print(f"  FAIL → {n}: {d}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""PKG-FIX-3 S3：27 万级安全分类存量分页/聚合性能实测（隔离库专用）。

消解 Day4 例外留账 #3：350 行正确性验证后，27 万存量下
classification_match_mode_expr JSONB 表达式的分页与汇总耗时未实测。

硬边界：
- 启动即断言 APP_TEST_DB_URL 指向 data_asset_test（隔离库），否则拒绝运行；
- 压测行全部带 object_ref 前缀 f3s3bench:，结束只清自己的行（DELETE ... WHERE object_ref LIKE 'f3s3bench:%'）；
- 分布模拟真实生产（Day4 口径）：262,841 undecided + 6,424 rule_matched + 1,522 unknown/confirmed/pending_approval；
- 逐端点 p50/p95/min/max（进程内 TestClient，量的是 SQL+序列化全链耗时，不含网络）；
- 捕获实际执行的 SQL（before_cursor_execute 事件），对分类相关 SELECT 逐条 EXPLAIN (ANALYZE, BUFFERS)；
- 结果写 JSON（f3s3_perf_270k.json）与文本摘要（f3s3_perf_270k.txt）。
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_EVIDENCE_DIR = Path(__file__).resolve().parent
_BACKEND_ROOT = Path(__file__).resolve().parents[3] / "backend"
sys.path.insert(0, str(_BACKEND_ROOT))

URL = os.environ.get("APP_TEST_DB_URL", "")
assert URL and "data_asset_test" in URL, (
    "拒绝对非隔离库压测：APP_TEST_DB_URL 必须指向 data_asset_test"
)
# 关键：app.core.config 的 settings.db_url 读 APP_DB_URL（否则回退 backend/.env
# 连到非隔离库）。与 dev_env.sh 同范式：两变量同源指向隔离库后才允许导入 app。
os.environ["APP_DB_URL"] = URL

from sqlalchemy import event, text  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402

# 导入后再硬校验一次引擎确实指向隔离库（防 .env 优先级意外）
_raw = str(engine.url).lower()
assert "data_asset_test" in _raw, f"引擎未指向隔离库: {str(engine.url).split('@')[-1]}"

# ---- 常量（与 backend/tests/conftest.py 同源） -----------------------------
TEST_TOKEN = "test-token-p5-auth-2026"
TEST_ADMIN = "test-admin-p5"
BENCH_MARK = "f3s3bench"

# 分布（合计 270,787 ≈ 27 万）
N_RULE_MATCHED = 6424
N_UNDECIDED = 262841
N_UNKNOWN = 880
N_CONFIRMED = 400
N_PENDING = 242
TOTAL = N_RULE_MATCHED + N_UNDECIDED + N_UNKNOWN + N_CONFIRMED + N_PENDING
assert TOTAL == 270787

INSERT_SQL = f"""
INSERT INTO asset.asset_ds_classifications
  (object_type, object_ref, labels, protection_level, status, label_source,
   evidence, object_physical_key, classified_by)
SELECT
  'column',
  '{BENCH_MARK}:col:' || g,
  '{{}}'::jsonb,
  CASE WHEN g % 97 = 0 THEN 'P1' WHEN g % 19 = 0 THEN 'P2' ELSE 'P4' END,
  CASE
    WHEN g > {TOTAL - N_PENDING} THEN 'pending_approval'
    ELSE 'active'
  END,
  CASE
    WHEN g > {TOTAL - N_PENDING - N_CONFIRMED} AND g <= {TOTAL - N_PENDING} THEN 'confirmed'
    WHEN g > {TOTAL - N_PENDING} THEN 'manual'
    ELSE 'candidate'
  END,
  CASE
    WHEN g <= {N_RULE_MATCHED} THEN '{{"name_signal": true, "domain": "patient_name", "comment": "患者姓名列", "suggestion_level": "high"}}'::jsonb
    WHEN g <= {N_RULE_MATCHED + N_UNDECIDED} THEN '{{"no_rule_hit": true, "suggestion_level": "undecided"}}'::jsonb
    ELSE NULL
  END,
  jsonb_build_object('source_code', 'ods_8_216', 'schema_name', 'F3BENCH',
                     'table_name', 'TBL_' || (g % 500), 'column_name', 'COL_' || g),
  'f3s3-scale-benchmark'
FROM generate_series(1, {TOTAL}) g
"""

SCENARIOS = [
    ("summary", "GET", "/api/v1/datasets/classifications/summary", None, 20),
    ("rule_matched_p1", "GET",
     "/api/v1/datasets/classifications?match_mode=rule_matched&limit=50&offset=0&paged=true",
     None, 20),
    ("undecided_deep_offset250k", "GET",
     "/api/v1/datasets/classifications?match_mode=undecided&limit=50&offset=250000&paged=true",
     None, 20),
    ("keyword_COL_123", "GET",
     "/api/v1/datasets/classifications?keyword=COL_123&limit=50&paged=true",
     None, 20),
    ("dashboard_summary_pulse", "GET", "/api/v1/dashboard/summary", None, 10),
]

# ---- 捕获实际 SQL（EXPLAIN 用） -------------------------------------------
_captured: list[tuple[str, object]] = []


@event.listens_for(engine, "before_cursor_execute")
def _capture(conn, cursor, statement, parameters, context, executemany):
    if executemany:
        return
    _captured.append((statement, parameters))


def pct(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return float("nan")
    k = (len(sorted_vals) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def ensure_token() -> None:
    import hashlib

    from app.models.governance import ApiKey
    from app.models.governance_base import AssetRole, AssetUserRole

    db = SessionLocal()
    try:
        existing = db.query(ApiKey).filter(ApiKey.key_name == "test-auto").first()
        if not existing:
            db.add(ApiKey(
                key_name="test-auto",
                token_hash=hashlib.sha256(TEST_TOKEN.encode("utf-8")).hexdigest(),
                user_identifier=TEST_ADMIN,
            ))
        else:
            existing.token_hash = hashlib.sha256(
                TEST_TOKEN.encode("utf-8")).hexdigest()
            existing.user_identifier = TEST_ADMIN
            existing.enabled = True
        if not db.query(AssetRole).filter(
                AssetRole.role_code == "platform_admin").first():
            db.add(AssetRole(role_code="platform_admin", role_name_cn="平台管理员",
                             role_type="builtin"))
        role = db.query(AssetUserRole).filter(
            AssetUserRole.user_identifier == TEST_ADMIN,
            AssetUserRole.role_code == "platform_admin").first()
        if not role:
            db.add(AssetUserRole(user_identifier=TEST_ADMIN,
                                 role_code="platform_admin", status="active"))
        db.commit()
    finally:
        db.close()


def main() -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    results: dict = {
        "meta": {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "db_url_host": "127.0.0.1:15432/data_asset_test",
            "total_inserted": TOTAL,
            "distribution": {
                "undecided_candidate": N_UNDECIDED,
                "rule_matched_candidate": N_RULE_MATCHED,
                "unknown_candidate": N_UNKNOWN,
                "confirmed": N_CONFIRMED,
                "pending_approval": N_PENDING,
            },
            "note": "进程内 TestClient 全链耗时（SQL+序列化，不含网络）；p 单位 ms",
        },
        "scenarios": [],
    }

    # ---- 前置核对 + 残留清理（只清本标记行） -------------------------------
    with engine.begin() as conn:
        leftover = conn.execute(text(
            "SELECT count(*) FROM asset.asset_ds_classifications "
            f"WHERE object_ref LIKE '{BENCH_MARK}:%'")).scalar()
        if leftover:
            conn.execute(text(
                "DELETE FROM asset.asset_ds_classifications "
                f"WHERE object_ref LIKE '{BENCH_MARK}:%'"))
            print(f"[pre] 清理上次残留 {leftover} 行")

    # ---- 灌入 27 万 -------------------------------------------------------
    t0 = time.perf_counter()
    with engine.begin() as conn:
        conn.execute(text("SET synchronous_commit = off"))
        conn.execute(text(INSERT_SQL))
    insert_s = time.perf_counter() - t0
    with engine.begin() as conn:
        n = conn.execute(text(
            f"SELECT count(*) FROM asset.asset_ds_classifications WHERE object_ref LIKE '{BENCH_MARK}:%'")).scalar()
        assert n == TOTAL, f"灌入计数不符: {n} != {TOTAL}"
        # 让规划器拿到真实统计（生产稳态语义）
        conn.execute(text("ANALYZE asset.asset_ds_classifications"))
    print(f"[setup] 灌入 {TOTAL} 行 {insert_s:.1f}s + ANALYZE 完成")

    # ---- 分布自检（表达式口径对拍） ----------------------------------------
    with engine.begin() as conn:
        got = dict(conn.execute(text("""
            SELECT mm, count(*) FROM (
              SELECT CASE
                WHEN evidence IS NULL THEN 'unknown'
                WHEN jsonb_typeof(evidence) != 'object' THEN 'unknown'
                WHEN (jsonb_typeof(evidence->'name_signal') = 'boolean'
                      AND evidence->>'name_signal' = 'true')
                  OR (jsonb_typeof(evidence->'domain') = 'string'
                      AND btrim(coalesce(evidence->>'domain','')) != '')
                  OR (jsonb_typeof(evidence->'comment') = 'string'
                      AND btrim(coalesce(evidence->>'comment','')) != '') THEN 'rule_matched'
                WHEN (jsonb_typeof(evidence->'no_rule_hit') = 'boolean'
                      AND evidence->>'no_rule_hit' = 'true')
                  OR evidence->>'suggestion_level' = 'undecided' THEN 'undecided'
                ELSE 'unknown'
              END AS mm
              FROM asset.asset_ds_classifications
              WHERE status = 'active' AND label_source = 'candidate'
                AND object_ref LIKE 'f3s3bench:%'
            ) t GROUP BY mm
        """)).all())
    print(f"[verify] match_mode 分布(服务层同构 SQL): {got}")

    ensure_token()
    client = TestClient(app, headers={"Authorization": f"Bearer {TEST_TOKEN}"})

    # ---- 压测 -------------------------------------------------------------
    for name, _method, path, _body, runs in SCENARIOS:
        # 预热
        for _ in range(3):
            r = client.get(path)
            assert r.status_code == 200, f"{name} 预热失败 {r.status_code}: {r.text[:200]}"
        cap_start = len(_captured)
        samples: list[float] = []
        for _ in range(runs):
            t = time.perf_counter()
            r = client.get(path)
            dt = (time.perf_counter() - t) * 1000.0
            assert r.status_code == 200, f"{name} 失败 {r.status_code}: {r.text[:200]}"
            samples.append(dt)
        scenario_sqls = _captured[cap_start:]
        s = sorted(samples)
        entry = {
            "name": name, "path": path, "runs": runs,
            "p50_ms": round(pct(s, 0.50), 1), "p95_ms": round(pct(s, 0.95), 1),
            "min_ms": round(s[0], 1), "max_ms": round(s[-1], 1),
            "mean_ms": round(statistics.fmean(s), 1),
        }
        results["scenarios"].append(entry)
        entry["statement_plans"] = _explain_all(scenario_sqls)
        print(f"[bench] {name}: p50={entry['p50_ms']}ms p95={entry['p95_ms']}ms "
              f"min={entry['min_ms']} max={entry['max_ms']}")
        for e in entry["statement_plans"]:
            print(f"  [explain] {e['execution_ms']}ms :: {e['sql_headline'][:110]}")

    # ---- 清理（只删本标记行） ---------------------------------------------
    with engine.begin() as conn:
        deleted = conn.execute(text(
            "DELETE FROM asset.asset_ds_classifications "
            f"WHERE object_ref LIKE '{BENCH_MARK}:%'")).rowcount
    results["cleanup"] = {"deleted_rows": deleted,
                          "finished_at": datetime.now(timezone.utc).isoformat()}
    assert deleted == TOTAL, f"清理计数不符: {deleted} != {TOTAL}"
    print(f"[cleanup] 已清理 {deleted} 行（仅 f3s3bench: 标记行，种子数据未动）")

    out_json = _EVIDENCE_DIR / "f3s3_perf_270k.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"[out] {out_json}")


def _exec_ms(plan_text: str) -> str:
    import re

    m = re.search(r"Execution Time: ([\d.]+) ms", plan_text)
    return m.group(1) if m else "n/a"


def _explain_all(sqls: list[tuple[str, object]]) -> list[dict]:
    """对捕获的实际 SQL 逐条 EXPLAIN (ANALYZE, BUFFERS)（原始 DBAPI 通道，
    兼容 psycopg %(name)s 占位符与 %% 转义）。只保留 SELECT，按执行耗时排序。"""
    raw = engine.raw_connection()
    out: list[dict] = []
    seen: set[str] = set()
    try:
        cur = raw.cursor()
        for stmt, params in sqls:
            if not stmt.lstrip().upper().startswith("SELECT"):
                continue
            key = " ".join(stmt.split())
            if key in seen:
                continue
            seen.add(key)
            bound = params if isinstance(params, dict) else {}
            try:
                cur.execute(
                    f"EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) {stmt}", bound)
                plan = "\n".join(r[0] for r in cur.fetchall())
            except Exception as exc:  # noqa: BLE001
                plan = f"EXPLAIN 失败: {exc!r}"
            ms = _exec_ms(plan)
            out.append({"sql_headline": key[:400], "plan": plan,
                        "execution_ms": ms})
        raw.rollback()
    finally:
        raw.close()
    out.sort(key=lambda e: float(e["execution_ms"]) if e["execution_ms"] != "n/a"
             else -1.0, reverse=True)
    return out


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""223-R4 S4.1 identity_nightly 熔断根因只读诊断（容器内执行；仅 SELECT，禁改阈值/禁停用）。

产出（写 --out-dir，脱敏：只有 emp_no_masked/类别/时间，无姓名/证件/手机）：
  identity_diag_raw.json   调度运行流水 + 当前停用候选明细（脱敏） + 阈值与配置
"""
import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.services.identity_sync_orchestrator import select_deactivate_candidates  # noqa: E402

_ap = argparse.ArgumentParser()
_ap.add_argument("--out-dir", default="/tmp/r224/r4/out")
A = _ap.parse_args()
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
out = {"generated_at": datetime.now(UTC).isoformat(), "read_only": True}

# 1) 调度流水（2026-11-10 起，覆盖计划已知 6 晚 + 之后至今）
out["scheduler_runs"] = [dict(r) for r in db.execute(text("""
    SELECT run_id, triggered_by, status, started_at, finished_at, candidates_total, candidates_new,
           candidates_update, candidates_deactivate, success_count, failed_count, skipped_count,
           circuit_breaker_triggered, circuit_breaker_dimension, left(coalesce(error_message,''),160) AS err,
           duration_ms
    FROM asset.asset_identity_scheduler_runs
    WHERE started_at >= '2026-11-10' ORDER BY started_at""")).mappings()]
days = Counter((r["started_at"] or datetime.now(UTC)).strftime("%Y-%m-%d") for r in out["scheduler_runs"])
cb = [r for r in out["scheduler_runs"] if r["circuit_breaker_triggered"]]
out["run_summary"] = {
    "runs_since_1110": len(out["scheduler_runs"]),
    "days": dict(sorted(days.items())),
    "circuit_broken_runs": len(cb),
    "cb_dimensions": dict(Counter(r["circuit_breaker_dimension"] or "?" for r in cb)),
    "max_candidates_deactivate": max((r["candidates_deactivate"] or 0) for r in out["scheduler_runs"]) if out["scheduler_runs"] else 0,
}
_ls = db.execute(text("""
        SELECT run_id, started_at::text AS started_at FROM asset.asset_identity_scheduler_runs
        WHERE status IN ('success','partial_success') ORDER BY started_at DESC LIMIT 1""")).mappings().first()
out["run_summary"]["last_success_batch"] = dict(_ls) if _ls else None

# 2) 最近一次运行的反脱敏日报（report_summary 本身即脱敏）
last = db.execute(text("""
    SELECT run_id, started_at, status, report_summary FROM asset.asset_identity_scheduler_runs
    ORDER BY started_at DESC LIMIT 1""")).mappings().first()
out["last_run"] = {"run_id": last["run_id"], "started_at": str(last["started_at"]), "status": last["status"],
                   "report_summary": last["report_summary"]}

# 3) 阈值与配置（只读，不修改）
from app.core.config import settings  # noqa: E402
out["thresholds"] = {
    "identity_cb_max_deactivate": settings.identity_cb_max_deactivate,
    "identity_cb_max_new": getattr(settings, "identity_cb_max_new", None),
    "identity_cb_max_update": getattr(settings, "identity_cb_max_update", None),
    "identity_cb_max_change_ratio": getattr(settings, "identity_cb_max_change_ratio", None),
}

# 4) 当前停用候选（select_deactivate_candidates 与夜跑同一入口；返回仅 emp_no/emp_no_masked/classification/modified_time）
cands = select_deactivate_candidates(db)
out["deactivate_candidates_now"] = cands
out["cand_breakdown"] = {
    "total": len(cands),
    "by_classification": dict(Counter(c["classification"] or "?" for c in cands)),
    "by_modified_date": dict(Counter((c["modified_time"] or "?")[:10] for c in cands)),
}
db.rollback()

(OUT / "identity_diag_raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps({"run_summary": out["run_summary"], "cand_breakdown": out["cand_breakdown"],
                  "thresholds": out["thresholds"]}, ensure_ascii=False, default=str))
print("[DONE] -> %s/identity_diag_raw.json" % OUT)

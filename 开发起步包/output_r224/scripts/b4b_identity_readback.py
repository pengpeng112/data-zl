"""224-B4b S3.1 身份夜跑只读复验（8.83 容器内执行；零写入）。

核验：最新 scheduler_runs 状态/熔断位、JHEMR 4 子同步（sync_batches 按批次聚合）、
用户裁决后 disabled 积压余量、熔断相关候选分布。
"""
import json

from sqlalchemy import text

from app.core.db import SessionLocal

db = SessionLocal()
out = {}

# 1) 最新 5 次调度运行
out["scheduler_runs_latest5"] = [dict(r) for r in db.execute(text("""
SELECT run_id, status, circuit_breaker_triggered, circuit_breaker_dimension, candidates_total,
       success_count, failed_count, skipped_count, started_at::text AS started_at
FROM asset.asset_identity_scheduler_runs ORDER BY started_at DESC LIMIT 5""")).mappings().all()]

# 2) 最新成功 run 的批次构成（person_classification × status × 双源状态）
out["latest_run_batches"] = [dict(r) for r in db.execute(text("""
SELECT b.person_classification, b.status, b.cdms_status, b.jhemr_status, COUNT(*) AS n
FROM asset.asset_identity_sync_batches b
WHERE b.scheduler_run_id = (SELECT run_id FROM asset.asset_identity_scheduler_runs
                            ORDER BY started_at DESC LIMIT 1)
GROUP BY b.person_classification, b.status, b.cdms_status, b.jhemr_status""")).mappings().all()]

# 3) 双源决策现状（裁决后残量）
out["decision_dist_now"] = {r["desired_state"]: int(r["n"]) for r in db.execute(text(
    "SELECT desired_state, COUNT(*) AS n FROM asset.asset_identity_account_state_decisions "
    "GROUP BY desired_state")).mappings().all()}
out["disabled_now"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_identity_account_state_decisions "
    "WHERE desired_state='disabled'")).scalar())
out["disabled_execution_allowed"] = [dict(r) for r in db.execute(text(
    "SELECT execution_allowed, COUNT(*) AS n FROM asset.asset_identity_account_state_decisions "
    "WHERE desired_state='disabled' GROUP BY execution_allowed")).mappings().all()]

# 4) JHEMR 子同步任务名（最近 7 天 batches 有无 JHEMR 痕迹）
out["recent_jhemr_batches"] = [dict(r) for r in db.execute(text("""
SELECT b.scheduler_run_id, b.jhemr_status, COUNT(*) AS n, MAX(b.created_at)::text AS last_at
FROM asset.asset_identity_sync_batches b
WHERE b.jhemr_status IS NOT NULL AND b.created_at >= NOW() - INTERVAL '7 days'
GROUP BY b.scheduler_run_id, b.jhemr_status ORDER BY last_at DESC LIMIT 8""")).mappings().all()]

db.close()
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

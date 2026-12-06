"""224 B3-S3.2 用户签批精准时间窗回读（只读；8.83 容器内执行）。

以 B1 发版时刻（2026-12-06 07:40，镜像 r224-20261206）为窗口起点，核对四类治理终态的真实落库
痕迹（禁只看总数、必须看时间窗与操作人）。输出 JSON 至 /tmp/r224/out/b3_signoff_readback.json。
"""
import json

from sqlalchemy import text

from app.core.db import SessionLocal

B1_TS = "2026-12-06 07:40:00+08"
db = SessionLocal()
out = {"b1_release_ts": B1_TS}

# 1) 值域：confirmed 总数（基线 62）+ B1 发版后增量 + 零占位确认校验
out["vd_confirmed_total"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_column_value_domains WHERE status='confirmed'")).scalar())
out["vd_confirmed_after_b1"] = [dict(r) for r in db.execute(text(
    "SELECT system_code, COUNT(*) AS n, MIN(confirmed_at) AS first_at, MAX(confirmed_at) AS last_at "
    "FROM asset.asset_column_value_domains "
    "WHERE status='confirmed' AND confirmed_at >= :t GROUP BY system_code ORDER BY n DESC"),
    {"t": B1_TS}).mappings().all()]
out["vd_confirmed_placeholder_after_b1"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_column_value_domains "
    "WHERE status='confirmed' AND confirmed_at >= :t AND (meaning IS NULL OR meaning IN "
    "('','待人工核实','待确认','待补充','未填写','实测取值（含义待人工/字典确认）'))"),
    {"t": B1_TS}).scalar())

# 2) 关系复核：approved/rejected 与 reviewed_at 分布（B1 后）
out["rel_review_status_dist"] = {r["review_status"]: int(r["n"]) for r in db.execute(text(
    "SELECT review_status, COUNT(*) AS n FROM asset.asset_relation_reviews GROUP BY review_status"
)).mappings().all()}
out["rel_reviewed_after_b1"] = [dict(r) for r in db.execute(text(
    "SELECT review_status, reviewer, COUNT(*) AS n FROM asset.asset_relation_reviews "
    "WHERE reviewed_at >= :t GROUP BY review_status, reviewer ORDER BY n DESC"),
    {"t": B1_TS}).mappings().all()]
# 误操作旧表检测：asset_relations 正式表若在 B1 后被改动（updated_at）
out["asset_relations_touched_after_b1"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_relations WHERE updated_at >= :t"),
    {"t": B1_TS}).scalar())

# 3) 分类：pending_approval 与 confirmed 计数（提案/审批两阶段）
out["cls_status_dist"] = {r["status"]: int(r["n"]) for r in db.execute(text(
    "SELECT status, COUNT(*) AS n FROM asset.asset_ds_classifications GROUP BY status")).mappings().all()}

# 4) 审计：id>3824 按 module,action,operator 分组
out["audit_after_3824"] = [dict(r) for r in db.execute(text(
    "SELECT module, action, operator, COUNT(*) AS n, MIN(created_at) AS first_at, "
    "MAX(created_at) AS last_at FROM asset.asset_govern_audit_logs "
    "WHERE id > 3824 GROUP BY module, action, operator ORDER BY MAX(created_at)")).mappings().all()]
out["audit_max_id"] = int(db.execute(text(
    "SELECT COALESCE(MAX(id),0) FROM asset.asset_govern_audit_logs")).scalar())

# 5) 身份夜跑最新 2 条（S3.1 一并回读）
out["identity_runs_latest2"] = [dict(r) for r in db.execute(text(
    "SELECT run_id, status, circuit_breaker_triggered, circuit_breaker_dimension, candidates_total, "
    "started_at FROM asset.asset_identity_scheduler_runs ORDER BY started_at DESC LIMIT 2"
)).mappings().all()]

db.close()
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

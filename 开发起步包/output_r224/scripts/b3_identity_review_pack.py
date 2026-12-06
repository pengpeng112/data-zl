"""224 B3-S3.1 方案 A：身份停用人工裁决复核包（只读导出；8.83 容器内执行）。

导出（全部脱敏：工号仅保留前 2 位 + *** + 后 1 位哈希指纹 4 位）：
  ① asset_identity_account_state_decisions 全量按 desired_state 分布；
  ② desired_state='disabled' 积压分批复核表（双源状态/原因/时间）；
  ③ 最新夜跑 run 的候选构成（按 sync_batches.person_classification）；
  ④ circuit_breaker 当前状态。
输出：/tmp/r224/out/identity_review_pack.json（AI 落盘为 b3_closure/identity_停用人工裁决复核包.md）。
"""
import json

from sqlalchemy import text

from app.core.db import SessionLocal


def mask(p: str) -> str:
    s = str(p or "")
    if len(s) <= 3:
        return (s[:1] + "***") if s else "***"
    return s[:2] + "***" + s[-1:]


db = SessionLocal()
out = {}

out["decision_dist"] = {r["desired_state"]: int(r["n"]) for r in db.execute(text(
    "SELECT desired_state, COUNT(*) AS n FROM asset.asset_identity_account_state_decisions "
    "GROUP BY desired_state")).mappings().all()}

out["disabled_total"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_identity_account_state_decisions "
    "WHERE desired_state='disabled'")).scalar())

rows = db.execute(text(
    "SELECT person_code, employee_state, employee_state_reason, user_state, user_state_reason, "
    "decision_reason, execution_allowed, blocked_reason, captured_at, transition_seq "
    "FROM asset.asset_identity_account_state_decisions "
    "WHERE desired_state='disabled' ORDER BY captured_at, person_code")).mappings().all()
out["disabled_rows"] = [{
    "person_masked": mask(r["person_code"]), "fingerprint4": str(abs(hash(str(r["person_code"]))))[-4:],
    "employee_state": r["employee_state"], "user_state": r["user_state"],
    "decision_reason": (r["decision_reason"] or "")[:60],
    "execution_allowed": r["execution_allowed"],
    "blocked_reason": (r["blocked_reason"] or "")[:60],
    "captured_at": str(r["captured_at"]), "transition_seq": r["transition_seq"],
} for r in rows]

out["latest_run_candidates"] = [dict(r) for r in db.execute(text(
    "SELECT b.person_classification, b.status, COUNT(*) AS n "
    "FROM asset.asset_identity_sync_batches b "
    "WHERE b.scheduler_run_id = (SELECT run_id FROM asset.asset_identity_scheduler_runs "
    "ORDER BY started_at DESC LIMIT 1) GROUP BY b.person_classification, b.status")).mappings().all()]

out["circuit_breaker"] = [dict(r) for r in db.execute(text(
    "SELECT * FROM asset.asset_identity_circuit_breaker ORDER BY id DESC LIMIT 2")).mappings().all()]

db.close()
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

"""D4 dry-run 差异诊断（只读）：库内 draft 形态 / JHEMR L0 method 分布 / self_fk blocked 明细。"""
import json

from sqlalchemy import text

from app.core.db import SessionLocal

db = SessionLocal()
out = {}

# 1) 库内 r223_t5_declared_fk draft 样例（看 from_table/system/source 列的真实形式）
rows = db.execute(text("""
SELECT id, relation_scope, from_system_code, from_source_code, from_table, from_columns,
       to_system_code, to_source_code, to_table, to_columns, confidence, validation_status
FROM asset.asset_relation_reviews
WHERE relation_scope LIKE 'r223%' AND review_status='draft' LIMIT 5
""")).mappings().all()
out["draft_samples"] = [dict(r) for r in rows]
n = db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_relation_reviews "
    "WHERE relation_scope LIKE 'r223%' AND review_status='draft'")).scalar()
out["r223_draft_total"] = int(n)
scope_rows = db.execute(text(
    "SELECT relation_scope, COUNT(*) AS n FROM asset.asset_relation_reviews "
    "WHERE review_status='draft' GROUP BY relation_scope")).mappings().all()
out["draft_by_scope"] = {r["relation_scope"]: r["n"] for r in scope_rows}

# 2) JHEMR L0：evidence method 分布（pending 行）
rows = db.execute(text("""
SELECT e.method, COUNT(DISTINCT d.id) AS n
FROM asset.asset_column_value_domains d
JOIN asset.asset_column_value_domain_evidences e ON e.domain_id = d.id
WHERE d.system_code='JHEMR' AND d.status='pending'
GROUP BY e.method ORDER BY n DESC LIMIT 8
""")).mappings().all()
out["jhemr_pending_evidence_methods"] = [dict(r) for r in rows]

db.close()
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

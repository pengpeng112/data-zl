"""L0 深度诊断（只读）：JHEMR/jhcdr 值域分布与 evidence method 全景。"""
import json

from sqlalchemy import text

from app.core.db import SessionLocal

db = SessionLocal()
out = {}

out["jhemr_by_status"] = {r["status"]: int(r["n"]) for r in db.execute(text(
    "SELECT status, COUNT(*) AS n FROM asset.asset_column_value_domains "
    "WHERE system_code='JHEMR' GROUP BY status")).mappings().all()}

out["jhemr_jhcdr_by_status"] = {r["status"]: int(r["n"]) for r in db.execute(text(
    "SELECT d.status, COUNT(*) AS n FROM asset.asset_column_value_domains d "
    "WHERE d.system_code='JHEMR' AND d.table_name LIKE 'jhcdr%' GROUP BY d.status"
)).mappings().all()}

out["ev_method_zimiao_all_sys"] = {r["method"]: int(r["n"]) for r in db.execute(text(
    "SELECT e.method, COUNT(DISTINCT d.id) AS n FROM asset.asset_column_value_domain_evidences e "
    "JOIN asset.asset_column_value_domains d ON e.domain_id = d.id "
    "WHERE e.method LIKE '%自描述%' OR e.method LIKE '%L0%' GROUP BY e.method LIMIT 5"
)).mappings().all()}

out["jhemr_ev_methods_top"] = [dict(r) for r in db.execute(text(
    "SELECT e.method, COUNT(DISTINCT d.id) AS n FROM asset.asset_column_value_domain_evidences e "
    "JOIN asset.asset_column_value_domains d ON e.domain_id = d.id "
    "WHERE d.system_code='JHEMR' GROUP BY e.method ORDER BY n DESC LIMIT 10"
)).mappings().all()]

out["all_sys_status_dist"] = {r["system_code"]: int(r["n"]) for r in db.execute(text(
    "SELECT system_code, COUNT(*) AS n FROM asset.asset_column_value_domains "
    "WHERE system_code IN ('JHEMR','JHCDR','JHEMR_CDR') GROUP BY system_code"
)).mappings().all()}

db.close()
print(json.dumps(out, ensure_ascii=False, indent=1))

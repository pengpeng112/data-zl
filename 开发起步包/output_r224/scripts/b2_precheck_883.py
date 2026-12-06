"""224 B2 前置只读核查（8.83 容器内执行；全程只读 SELECT/ls，零写入）。

收集：① 4 系统 253 占位行现状 ② MED_VALUE_TYPE_DICT 列结构（核实 dict_name_col）
③ SDDW_PROD/CORE2DB credential_ref 现状（S3.4 用）④ identity 夜跑最新 3 条（S3.1 用）。
"""
import json

from sqlalchemy import text

from app.core.db import SessionLocal

out = {}
db = SessionLocal()

rows = db.execute(text("""
SELECT system_code, COUNT(*) AS n
FROM asset.asset_column_value_domains
WHERE system_code IN ('MOBILE_NURSING','LIS_SOURCE','DOCARE','EMERGENCY_CLINIC')
  AND status = 'pending'
  AND (meaning IS NULL OR meaning IN ('', '待人工核实', '待确认', '待补充', '未填写',
                                      '实测取值（含义待人工/字典确认）'))
GROUP BY system_code
""")).mappings().all()
out["pending_placeholder_by_sys"] = {r["system_code"]: r["n"] for r in rows}

rows = db.execute(text("""
SELECT column_name, data_type FROM asset.asset_columns
WHERE system_code = 'EMERGENCY_CLINIC' AND schema_name = 'CLINIC'
  AND table_name = 'MED_VALUE_TYPE_DICT' ORDER BY column_name
""")).mappings().all()
out["med_value_type_dict_cols"] = [dict(r) for r in rows]

rows = db.execute(text("""
SELECT system_code, credential_ref, target_host, port, service_name
FROM asset.asset_data_sources WHERE system_code IN ('SDDW_PROD', 'CORE2DB')
""")).mappings().all()
out["sddw_sources"] = [dict(r) for r in rows]

rows = db.execute(text("""
SELECT run_id, status, circuit_breaker_triggered, circuit_breaker_dimension, candidates_total,
       success_count, failed_count, skipped_count, started_at
FROM asset.asset_identity_scheduler_runs ORDER BY started_at DESC LIMIT 3
""")).mappings().all()
out["identity_runs"] = [dict(r) for r in rows]

db.close()
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

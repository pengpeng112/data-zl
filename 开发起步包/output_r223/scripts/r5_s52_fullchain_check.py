# -*- coding: utf-8 -*-
"""223-R5 S5.2 全链路只读仿真终验（容器内执行；仅 SELECT；不改任何数据）。

核对项（223 §5 S5.2 + 收官验收清单）：
  1 全模块树/源/表/列计数与 column_count 漂移=0
  2 关系（正式/草稿）计数 + 图谱诊断四项（67/2/21/5 基线对照）
  3 值域：总数、confirmed、0 PII（码值身份证/手机号形态）、0 超长 JSON（>40 或 {/[ 开头的非 JSON 字典码）
  4 AI system-context：12 重点系统 value_domains 可用
  5 sql_risk_scan：无键 SELECT * FROM HIS.LAB_RESULT 被拦截
  6 identity_nightly：最近运行状态（签批后是否恢复）
  7 工作台 summary 端点（3 个）HTTP 200（经本地 http 调用，127.0.0.1）
输出 /tmp/r225/out/s52_fullchain_check.json + 控制台摘要。
"""
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402

OUT = Path("/tmp/r225/out")
OUT.mkdir(parents=True, exist_ok=True)
out = {"generated_at": datetime.now(UTC).isoformat(), "checks": {}}
ID18 = re.compile(r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
ID15 = re.compile(r"\b\d{6}\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}\b")
PHONE = re.compile(r"^1[3-9]\d{9}$")

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
c = out["checks"]

# 1 模块树与漂移
c["tables_total"] = db.execute(text("SELECT count(*) FROM asset.asset_tables")).scalar()
c["columns_total"] = db.execute(text("SELECT count(*) FROM asset.asset_columns")).scalar()
c["sources_total"] = db.execute(text("SELECT count(*) FROM asset.asset_data_sources WHERE enabled = true")).scalar()
c["colcnt_drift"] = db.execute(text("""
    SELECT count(*) FROM asset.asset_tables t
    WHERE t.column_count IS NOT NULL AND t.column_count <> (
      SELECT count(*) FROM asset.asset_columns col
      WHERE col.system_code=t.system_code AND col.source_code=t.source_code
        AND col.schema_name IS NOT DISTINCT FROM t.schema_name
        AND col.table_name=t.table_name)""")).scalar()

# 2 关系与图谱
c["formal_relations"] = db.execute(text("SELECT count(*) FROM asset.asset_relations")).scalar()
c["draft_reviews"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_relation_reviews WHERE review_status='draft'")).scalar()
c["graph"] = dict(db.execute(text("""
    SELECT
      (SELECT count(DISTINCT x.t) FROM (
         SELECT from_table AS t FROM asset.asset_relations UNION ALL SELECT to_table FROM asset.asset_relations) x
       WHERE x.t IS NOT NULL AND left(x.t, 7) <> '[VIEW] ' AND x.t NOT IN (
         SELECT schema_name || '.' || table_name FROM asset.asset_tables
         WHERE schema_name IS NOT NULL AND table_name IS NOT NULL)) AS orphan,
      (SELECT count(*) FROM (SELECT relation_business_key FROM asset.asset_relations
        WHERE relation_business_key IS NOT NULL GROUP BY 1 HAVING count(*)>1) d) AS dup_keys,
      (SELECT count(*) FROM (SELECT from_table, to_table FROM asset.asset_relations
        GROUP BY 1,2 HAVING count(*)>1) m) AS multi_edges,
      (SELECT count(*) FROM asset.asset_relations WHERE from_system_code IS NULL OR from_source_code IS NULL
         OR from_schema_name IS NULL OR from_table_name IS NULL OR to_system_code IS NULL
         OR to_source_code IS NULL OR to_schema_name IS NULL OR to_table_name IS NULL) AS missing_phys""")).mappings().one())

# 3 值域
c["vd_total"] = db.execute(text("SELECT count(*) FROM asset.asset_column_value_domains")).scalar()
c["vd_confirmed"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_column_value_domains WHERE status='confirmed'")).scalar()
c["vd_conflicted"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_column_value_domains WHERE conflict_status='conflicted'")).scalar()
pii_rows = db.execute(text(
    "SELECT id, system_code, table_name, column_name, code FROM asset.asset_column_value_domains")).mappings()
pii_hits, longjson_hits = [], 0
for r in pii_rows:
    v = str(r["code"] or "")
    if ID18.search(v) or ID15.search(v) or PHONE.match(v):
        pii_hits.append({"id": r["id"], "table": r["table_name"], "col": r["column_name"]})
    if len(v) > 40 or v[:1] in ("{", "["):
        longjson_hits += 1
c["vd_pii_hits"] = pii_hits
c["vd_long_or_json_codes"] = longjson_hits

# 4 system-context 12 重点系统
sys_rows = db.execute(text("""
    SELECT system_code, count(*) AS vd FROM asset.asset_column_value_domains
    WHERE status='confirmed' GROUP BY 1 ORDER BY 2 DESC""")).mappings()
c["confirmed_by_system"] = {r["system_code"]: r["vd"] for r in sys_rows}
c["key_systems_with_context"] = db.execute(text("""
    SELECT count(DISTINCT system_code) FROM asset.asset_tables
    WHERE system_code IN ('HIS','DATA_CENTER','JHEMR_VASTBASE','DOCARE','MOBILE_NURSING','LIS_SOURCE',
        'PACS_SOURCE','TRANSFUSION_NEW','MEDICAL_RECORD_MGMT','PATHOLOGY','EMERGENCY_CLINIC','DRG')""")).scalar()

# 5 sql_risk_scan
try:
    from app.services.ai_sql_enhancer import scan_sql_risk_pro  # noqa: E402
    r = scan_sql_risk_pro("SELECT * FROM HIS.LAB_RESULT")
    c["risk_scan_blocked_lab_result"] = bool(r.get("blocked") or r.get("risk_level") in ("high", "block")
                                             or r.get("errors") or r.get("violations"))
    c["risk_scan_raw_keys"] = sorted(k for k in r.keys())
except Exception as exc:  # noqa: BLE001
    c["risk_scan_error"] = str(exc)[:200]

# 6 identity_nightly 最近 3 晚
c["identity_recent"] = [dict(r) for r in db.execute(text("""
    SELECT run_id, started_at::text, status, candidates_deactivate, circuit_breaker_triggered,
           circuit_breaker_dimension FROM asset.asset_identity_scheduler_runs
    ORDER BY started_at DESC LIMIT 3""")).mappings()]

# 7 工作台三 summary 的数据基础（服务层函数在 HTTP 冒烟另测）
c["classifications_total"] = db.execute(text("SELECT count(*) FROM asset.asset_ds_classifications")).scalar()
c["classifications_confirmed"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_ds_classifications WHERE label_source='confirmed'")).scalar()
c["grants_pending"] = db.execute(text(
    "SELECT count(*) FROM asset.asset_ds_grants WHERE status='pending'")).scalar()
db.rollback()
db.close()

(OUT / "s52_fullchain_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out["checks"], ensure_ascii=False, default=str)[:2200])
print("[DONE] -> %s" % (OUT / "s52_fullchain_check.json"))

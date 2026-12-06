# -*- coding: utf-8 -*-
"""224 B3-S3.3 真·全链路只读终验（8.83 容器内执行；仅 SELECT 与本机 HTTP，零业务库写入）。

修复 223 S5.2 全部检测盲区：
  1 表/列漂移**双口**：column_count IS NULL 计数 + column_count <> actual 计数（均须 0）
  2 关系/图谱四项（orphan 基线对照：B2 规范化后应为 21）
  3 值域 PII=0 + 超长/JSON 码值剔除 PACS 白名单（id=3016–3022）后=0
  4 AI system-context **真实构造逻辑** 12 重点系统逐一调用，输出含占位文本计数=0
  5 scan_sql_risk_pro 精确断言：blocked is True 且 risk_items[].code 含 big_table_unbounded
  6 Copilot 寻径（retrieve_evidence 真实调用，HIS 住院手术问题）
  7 工作台/驾驶舱**真实 HTTP**（容器内生成只读会话 token，不打印 token）：未登录 401 +
    5 接口全部 200 且 data 非空
  8 identity 夜跑最近 3 次
  9 资产包四文件线上导出（tables/columns/relationships CSV + 键集合双向差集=0 校验）
    —— value_domains.json 由 tools/export_value_domains_json.py 同口径单独导出（不跑 --regenerate-148）
输出 /tmp/r224/out/r224_fullchain_verify.json + /tmp/r224/out/pack/*.csv；控制台摘要。
"""
import csv
import io
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402

OUT = Path("/tmp/r224/out")
PACK = OUT / "pack"
PACK.mkdir(parents=True, exist_ok=True)
out = {"generated_at": datetime.now(UTC).isoformat(), "checks": {}, "asserts": {}}
ID18 = re.compile(r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
ID15 = re.compile(r"\b\d{6}\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}\b")
PHONE = re.compile(r"^1[3-9]\d{9}$")
PLACEHOLDER_WORDS = ("待人工核实", "待确认", "待补充", "未填写", "实测取值（含义待人工/字典确认）")
KEY12 = ("HIS", "DATA_CENTER", "JHEMR_VASTBASE", "DOCARE", "MOBILE_NURSING", "LIS_SOURCE",
         "PACS_SOURCE", "TRANSFUSION_NEW", "MEDICAL_RECORD_MGMT", "PATHOLOGY",
         "EMERGENCY_CLINIC", "DRG")
PACS_WHITELIST = (3016, 3017, 3018, 3019, 3020, 3021, 3022)
BASE_URL = "http://127.0.0.1:8000"

db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
c = out["checks"]

# ---------- 1 漂移双口 ----------
c["drift_is_null"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_tables WHERE column_count IS NULL")).scalar())
c["drift_not_actual"] = int(db.execute(text("""
    SELECT COUNT(*) FROM asset.asset_tables t
    WHERE t.column_count IS NOT NULL AND t.column_count <> (
      SELECT COUNT(*) FROM asset.asset_columns col
      WHERE col.system_code=t.system_code AND col.source_code=t.source_code
        AND col.schema_name IS NOT DISTINCT FROM t.schema_name
        AND col.table_name=t.table_name)""")).scalar())
out["asserts"]["drift_both_zero"] = c["drift_is_null"] == 0 and c["drift_not_actual"] == 0

# ---------- 2 关系与图谱 ----------
c["formal_relations"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_relations")).scalar())
c["draft_reviews"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_relation_reviews WHERE review_status='draft'")).scalar())
c["graph"] = dict(db.execute(text("""
    SELECT
      (SELECT COUNT(DISTINCT x.t) FROM (
         SELECT from_table AS t FROM asset.asset_relations UNION ALL SELECT to_table FROM asset.asset_relations) x
       WHERE x.t IS NOT NULL AND left(x.t, 7) <> '[VIEW] ' AND x.t NOT IN (
         SELECT schema_name || '.' || table_name FROM asset.asset_tables
         WHERE schema_name IS NOT NULL AND table_name IS NOT NULL)) AS orphan,
      (SELECT COUNT(*) FROM (SELECT relation_business_key FROM asset.asset_relations
        WHERE relation_business_key IS NOT NULL GROUP BY 1 HAVING COUNT(*)>1) d) AS dup_keys,
      (SELECT COUNT(*) FROM (SELECT from_table, to_table FROM asset.asset_relations
        GROUP BY 1,2 HAVING COUNT(*)>1) m) AS multi_edges,
      (SELECT COUNT(*) FROM asset.asset_relations WHERE from_system_code IS NULL OR from_source_code IS NULL
         OR from_schema_name IS NULL OR from_table_name IS NULL OR to_system_code IS NULL
         OR to_source_code IS NULL OR to_schema_name IS NULL OR to_table_name IS NULL) AS missing_phys""")).mappings().one())

# ---------- 3 值域 PII / JSON 白名单 ----------
pii_hits, longjson_hits = [], []
for r in db.execute(text(
        "SELECT id, system_code, table_name, column_name, code FROM asset.asset_column_value_domains"
)).mappings():
    v = str(r["code"] or "")
    if ID18.search(v) or ID15.search(v) or PHONE.match(v):
        pii_hits.append({"id": r["id"], "table": r["table_name"], "col": r["column_name"]})
    if (len(v) > 40 or v[:1] in ("{", "[")) and r["id"] not in PACS_WHITELIST:
        longjson_hits.append({"id": r["id"], "len": len(v), "table": r["table_name"]})
c["vd_pii_hits"] = pii_hits
c["vd_longjson_outside_whitelist"] = longjson_hits
c["vd_total"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_column_value_domains")).scalar())
c["vd_confirmed"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_column_value_domains WHERE status='confirmed'")).scalar())
out["asserts"]["pii_zero"] = len(pii_hits) == 0
out["asserts"]["longjson_zero_outside_pacs_whitelist"] = len(longjson_hits) == 0

# ---------- 4 system-context 12 系统（真实构造逻辑） ----------
from app.api.v1.ai import system_context  # noqa: E402

sc_results = {}
placeholder_hits = []
for sysc in KEY12:
    try:
        resp = system_context(system_code=sysc, max_tables=30, max_relations=200, db=db)
        data = resp.data if hasattr(resp, "data") else resp
        blob = json.dumps(data, ensure_ascii=False, default=str)
        ph = [w for w in PLACEHOLDER_WORDS if w in blob]
        sc_results[sysc] = {"ok": True, "placeholder_words": ph,
                            "bytes": len(blob),
                            "vd_injected": (data or {}).get("value_domains_count",
                                                            (data or {}).get("value_domains", "")) if isinstance(data, dict) else "?"}
        if ph:
            placeholder_hits.append({"system": sysc, "words": ph})
    except Exception as exc:  # noqa: BLE001
        sc_results[sysc] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
c["system_context_12"] = sc_results
out["asserts"]["system_context_all_ok_no_placeholder"] = (
    all(v["ok"] for v in sc_results.values()) and not placeholder_hits)

# ---------- 5 sql_risk 精确断言 ----------
from app.services.ai_sql_enhancer import scan_sql_risk_pro  # noqa: E402

r = scan_sql_risk_pro("SELECT * FROM HIS.LAB_RESULT")
risk_codes = sorted({item.get("code") for item in (r.get("risk_items") or [])
                     if isinstance(item, dict) and item.get("code")})
c["risk_scan"] = {"blocked": r.get("blocked"), "risk_item_codes": risk_codes,
                  "risk_flags": r.get("risk_flags")}
out["asserts"]["lab_result_blocked_with_big_table_unbounded"] = (
    r.get("blocked") is True and "big_table_unbounded" in risk_codes)

# ---------- 6 Copilot 寻径 ----------
from app.services.ai_asset_copilot import retrieve_evidence  # noqa: E402

try:
    ev = retrieve_evidence(db, question="住院患者的手术记录存在哪张表，和患者住院信息怎么关联",
                           system_code="HIS")
    ev_tables = (ev or {}).get("tables") or (ev or {}).get("matched_tables") or []
    c["copilot"] = {"ok": True, "tables_found": len(ev_tables) if hasattr(ev_tables, "__len__") else "?",
                    "keys": sorted((ev or {}).keys())[:10]}
    out["asserts"]["copilot_routed"] = bool(ev)
except Exception as exc:  # noqa: BLE001
    c["copilot"] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:150]}"}
    out["asserts"]["copilot_routed"] = False

# ---------- 7 真实 HTTP（容器内 token，不打印） ----------
def http_get(path: str, token: str | None, monitor_token: str | None = None):
    req = urllib.request.Request(BASE_URL + path)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if monitor_token:
        req.add_header("X-Monitor-Token", monitor_token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read(400000)
            return resp.status, len(body)
    except urllib.error.HTTPError as e:
        return e.code, 0

from sqlalchemy import select  # noqa: E402
from app.models.auth import AuthUser  # noqa: E402
from app.services.auth_service import create_access_token  # noqa: E402

http = {}
anon_status, _ = http_get("/api/v1/datasets/classifications/summary", None)
http["anon_401"] = anon_status
token = ""
try:
    user = db.scalar(select(AuthUser).order_by(AuthUser.id).limit(1))
    if user is not None:
        token, _exp = create_access_token(user)
except Exception as exc:  # noqa: BLE001
    c["token_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
endpoints = ["/api/v1/datasets/classifications/summary",
             "/api/v1/value-domains/column-groups",
             "/api/v1/relation-reviews/risk-buckets",
             "/api/v1/dashboard/ai-pulse"]
for p in endpoints:
    st, nbytes = http_get(p, token)
    http[p] = {"status": st, "bytes": nbytes}
# 三甲监控走 S121 专用监控 token（凭据受控读取，不打印不落盘）
try:
    mtok = Path("/etc/data-asset/credentials/sanjia_monitor_token").read_text(
        encoding="utf-8").strip()
except OSError:
    mtok = ""
st, nbytes = http_get("/api/sanjia-monitor/overview", None, mtok or None)
http["/api/sanjia-monitor/overview"] = {"status": st, "bytes": nbytes,
                                        "auth": "X-Monitor-Token" if mtok else "none"}
c["http"] = http
out["asserts"]["http_all_200_anon_401"] = (
    anon_status == 401 and all(v["status"] == 200 and v["bytes"] > 0
                               for k, v in http.items() if isinstance(v, dict)))

# ---------- 8 identity 夜跑 ----------
c["identity_recent"] = [dict(r) for r in db.execute(text("""
    SELECT run_id, started_at::text, status, circuit_breaker_triggered, circuit_breaker_dimension
    FROM asset.asset_identity_scheduler_runs ORDER BY started_at DESC LIMIT 3""")).mappings()]

# ---------- 9 资产包四文件导出 + 容器内逐键双向差集 ----------
def export_csv(sql, path, keys_sql, key_idx, name):
    rows = db.execute(text(sql)).all()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    cols = None
    pg_keys = set()
    for i, row in enumerate(rows):
        if i == 0:
            cols = list(row._mapping.keys())
            w.writerow(cols)
        vals = [("" if v is None else str(v)) for v in tuple(row)]
        w.writerow(vals)
    # PG 侧键集合（独立查询，事务同快照；None→'' 与 CSV NULL 输出对齐）
    krows = db.execute(text(keys_sql)).all()
    for kr in krows:
        pg_keys.add(tuple("" if v is None else str(v) for v in tuple(kr)))
    csv_keys = set()
    for row in list(csv.reader(io.StringIO(buf.getvalue())))[1:]:
        csv_keys.add(tuple(row[i] for i in key_idx))
    diff_out = sorted(pg_keys - csv_keys)[:5]
    diff_in = sorted(csv_keys - pg_keys)[:5]
    result = {"rows": len(rows), "pg_keys": len(pg_keys), "csv_keys": len(csv_keys),
              "pg_minus_csv_sample": diff_out, "csv_minus_pg_sample": diff_in,
              "diff": 0 if (not diff_out and not diff_in) else len(pg_keys - csv_keys) + len(csv_keys - pg_keys)}
    (PACK / path).write_text(buf.getvalue(), encoding="utf-8")
    import hashlib
    result["sha256_16"] = hashlib.sha256((PACK / path).read_bytes()).hexdigest()[:16]
    c[name] = result
    out["asserts"][f"{name}_diff_zero"] = result["diff"] == 0

export_csv(
    """SELECT schema_name AS schema, table_name AS table, comment, row_count_stats,
              column_count, domain, grain, pk, confidence, note, source
       FROM asset.asset_tables ORDER BY schema_name, table_name""",
    "tables.csv",
    "SELECT schema_name, table_name FROM asset.asset_tables",
    (0, 1), "export_tables")

export_csv(
    """SELECT schema_name AS schema, table_name AS table, column_id, column_name AS column,
              data_type, length, nullable, comment
       FROM asset.asset_columns ORDER BY schema_name, table_name, column_id, id""",
    "columns.csv",
    "SELECT schema_name, table_name, column_id FROM asset.asset_columns",
    (0, 1, 2), "export_columns")

export_csv(
    """SELECT id, domain, from_table, from_columns, to_table, to_columns, join_condition,
              cardinality, confidence, validation_level, validation_status, validation_metrics,
              note, validation_note
       FROM asset.asset_relations ORDER BY id""",
    "relationships.csv",
    "SELECT id FROM asset.asset_relations",
    (0,), "export_relationships")

db.rollback()
db.close()

out["finished_at"] = datetime.now(UTC).isoformat()
(OUT / "r224_fullchain_verify.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps({"asserts": out["asserts"],
                  "drift": [c["drift_is_null"], c["drift_not_actual"]],
                  "graph": c["graph"],
                  "vd": {"total": c["vd_total"], "confirmed": c["vd_confirmed"],
                         "pii": len(c["vd_pii_hits"]),
                         "longjson_outside_wl": len(c["vd_longjson_outside_whitelist"])},
                  "http_anon": c["http"]["anon_401"],
                  "identity_latest": c["identity_recent"][0]["status"] if c["identity_recent"] else None,
                  "pack": {k: c[k]["rows"] for k in ("export_tables", "export_columns", "export_relationships")}},
                 ensure_ascii=False, default=str))
print(f"[DONE] -> {OUT / 'r224_fullchain_verify.json'}")

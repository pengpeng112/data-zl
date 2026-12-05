"""222 T2-S2.2/S2.3 元数据差量 dry-run（容器内执行；--mode dry-run 默认，只发 SELECT）。

四子任务：
  1. HIS 身份方案影响行数（方案甲/乙；断言 HIS↔HIS_SOURCE 值域键重合=0，否则中止）
  2. NULL 端点补齐预览（只 deterministic_exact；ambiguous/unmapped 写 skipped_null_relations.csv）
  3. 元数据差量（来源 1 本地资产包 6 表 / 来源 2 fancyhis live / 来源 3 r205；
     schema 三规则映射 + 白名单 + 188 排除规则等价实现；只增不删）
  4. column_count 重算影响行数（含计划原 SQL 与四键修正版对比）

输出 /tmp/r222/out/t2_*.json/csv + dry_run_summary.json + dry_run_report.md。
不执行任何 DML；不打印凭据；输出不含患者明细。

输入（/tmp/r222/in/）：
  tables.csv / columns.csv                 本地资产包（来源 1）
  fancyhis_src_live_metadata_20261028.json 来源 2
  r205_sources/<源>/objects.csv+columns.csv 来源 3
  null_system_relations_map.json           T1 产物
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from app.core.db import engine
from sqlalchemy import text

_ap = argparse.ArgumentParser(description="222/223 元数据差量 dry-run")
_ap.add_argument("--in-dir", default="/tmp/r222/in")
_ap.add_argument("--out-dir", default="/tmp/r222/out")
_args, _ = _ap.parse_known_args()
IN = Path(_args.in_dir)
OUT = Path(_args.out_dir)
OUT.mkdir(parents=True, exist_ok=True)
NOW = datetime.now(UTC).astimezone().isoformat(timespec="seconds")

STOP_REASONS: list[str] = []


def q_ro(sql: str, params: dict | None = None):
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        return conn.execute(text(sql), params or {}).mappings().all()


def wtxt(name: str, s: str) -> None:
    (OUT / name).write_text(s, encoding="utf-8")
    print(f"[out] {name}")


def wjson(name: str, obj) -> None:
    wtxt(name, json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def wcsv(name: str, header: list[str], rows: list[dict]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=header)
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in header})
    (OUT / name).write_text(buf.getvalue(), encoding="utf-8-sig")
    print(f"[out] {name} rows={len(rows)}")


# ================================================================ 平台只读快照
print("[platform] loading snapshots ...")
systems = q_ro("SELECT system_code, system_name_cn, status, canonical_system_code FROM asset.asset_systems")
sources = q_ro("SELECT system_code, source_code, db_type FROM asset.asset_data_sources")
tables_all = q_ro("""
    SELECT id, system_code, source_code, schema_name, table_name, column_count, include_status
    FROM asset.asset_tables WHERE schema_name IS NOT NULL AND table_name IS NOT NULL""")
sys_by_code = {s["system_code"]: dict(s) for s in systems}
src_by_code = {s["source_code"]: dict(s) for s in sources}

# 全平台 (UPPER(schema),UPPER(table)) → 行（唯一键所有权判定）
plat_key: dict[tuple[str, str], dict] = {}
for t in tables_all:
    plat_key.setdefault(((t["schema_name"] or "").upper(), (t["table_name"] or "").upper()),
                        dict(t))
# 本源已见表： (source_code, UPPER(schema)) → {UPPER(table): row}
plat_by_src: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
for t in tables_all:
    plat_by_src[(t["source_code"] or "", (t["schema_name"] or "").upper())][
        (t["table_name"] or "").upper()] = dict(t)
# 平台列集合：(source_code, UPPER(schema), UPPER(table)) → set(UPPER(col))
plat_cols: dict[tuple[str, str, str], set[str]] = defaultdict(set)
for r in q_ro("""
    SELECT source_code, schema_name, table_name, upper(column_name) AS col
    FROM asset.asset_columns
    WHERE source_code IS NOT NULL AND schema_name IS NOT NULL
      AND table_name IS NOT NULL AND column_name IS NOT NULL"""):
    plat_cols[(r["source_code"] or "", (r["schema_name"] or "").upper(),
               (r["table_name"] or "").upper())].add(r["col"])

report: dict = {"generated_at": NOW, "mode": "dry-run", "tasks": {}}

# ================================================================ 任务 1：HIS 身份方案
try:
    his_keys = q_ro("""
        SELECT schema_name, table_name, column_name, code
        FROM asset.asset_column_value_domains WHERE system_code='HIS'""")
    hsrc_keys = q_ro("""
        SELECT schema_name, table_name, column_name, code
        FROM asset.asset_column_value_domains WHERE system_code='HIS_SOURCE'""")
    ks = lambda rows: {(r["schema_name"], r["table_name"], r["column_name"], r["code"]) for r in rows}
    overlap = ks(his_keys) & ks(hsrc_keys)
    if overlap:
        STOP_REASONS.append(f"HIS/HIS_SOURCE 值域键重合 {len(overlap)} 非零，中止 HIS 方案计算")
    refs = {}
    refs["asset_column_value_domains"] = q_ro(
        "SELECT count(*) AS n FROM asset.asset_column_value_domains WHERE system_code='HIS_SOURCE'")[0]["n"]
    refs["asset_relations_from"] = q_ro(
        "SELECT count(*) AS n FROM asset.asset_relations WHERE from_system_code='HIS_SOURCE'")[0]["n"]
    refs["asset_relations_to"] = q_ro(
        "SELECT count(*) AS n FROM asset.asset_relations WHERE to_system_code='HIS_SOURCE'")[0]["n"]
    refs["asset_relation_reviews_from"] = q_ro(
        "SELECT count(*) AS n FROM asset.asset_relation_reviews WHERE from_system_code='HIS_SOURCE'")[0]["n"]
    refs["asset_relation_reviews_to"] = q_ro(
        "SELECT count(*) AS n FROM asset.asset_relation_reviews WHERE to_system_code='HIS_SOURCE'")[0]["n"]
    refs["asset_data_sources"] = q_ro(
        "SELECT count(*) AS n FROM asset.asset_data_sources WHERE system_code='HIS_SOURCE'")[0]["n"]
    refs["asset_data_sources_list"] = [r["source_code"] for r in q_ro(
        "SELECT source_code FROM asset.asset_data_sources WHERE system_code='HIS_SOURCE'")]
    # S1.1 盘点到的其他 system 文本列引用（his_split_inventory 有值列逐一计数）
    inv = json.load(open(IN / "null_system_relations_map.json", encoding="utf-8"))  # 占位防缺失
    extra_cols = [
        ("asset_relation_recipes", "source_system"),
        ("asset_column_value_domain_evidences", "source_system"),
        ("asset_dict_medical_push_actions", "target_system"),
        ("asset_dict_medical_push_runs", "target_system"),
        ("asset_dict_sync_outbox", "target_system"),
    ]
    extra_refs = {}
    ident_ok = lambda s: bool(s) and all(ch.isalnum() or ch == "_" for ch in s)
    for tab, col in extra_cols:
        if not (ident_ok(tab) and ident_ok(col)):
            continue
        try:
            n = q_ro(f'SELECT count(*) AS n FROM asset."{tab}" WHERE "{col}" = \'HIS_SOURCE\'')[0]["n"]
            if n:
                extra_refs[f"{tab}.{col}"] = int(n)
        except Exception as exc:
            extra_refs[f"{tab}.{col}"] = f"ERR {type(exc).__name__}"
    plan_a_total = (int(refs["asset_column_value_domains"]) + int(refs["asset_relations_from"])
                    + int(refs["asset_relations_to"]) + int(refs["asset_relation_reviews_from"])
                    + int(refs["asset_relation_reviews_to"]) + int(refs["asset_data_sources"])
                    + sum(v for v in extra_refs.values() if isinstance(v, int)))
    his_task = {
        "vd_key_overlap": len(overlap),
        "assert_ok": len(overlap) == 0,
        "his_vd_keys": len(ks(his_keys)), "his_source_vd_keys": len(ks(hsrc_keys)),
        "plan_a": {
            "desc": "HIS_SOURCE 数据并入 HIS + canonical=HIS；现有代码按 system_code='HIS' 即可查全",
            "update_rows": {
                "asset_column_value_domains": int(refs["asset_column_value_domains"]),
                "asset_relations(from)": int(refs["asset_relations_from"]),
                "asset_relations(to)": int(refs["asset_relations_to"]),
                "asset_relation_reviews(from)": int(refs["asset_relation_reviews_from"]),
                "asset_relation_reviews(to)": int(refs["asset_relation_reviews_to"]),
                "asset_data_sources": int(refs["asset_data_sources"]),
                **{f"extra:{k}": v for k, v in extra_refs.items()},
            },
            "update_rows_total": plan_a_total,
            "set_canonical_rows": 1,
            "doc_sync_list": [
                ".agents/skills/hisuser-readonly-sql/SKILL.md",
                "取数/_query_context/context_his_source.json",
                "开发起步包/216_数据库连接说明_AI工具与项目通用.md",
                "全局 sjzc 技能（C:/Users/Administrator/.zcode/skills/sjzc/SKILL.md）同类描述",
                "开发起步包/数据资产_资产包/value_domains.json（重导后 system_code 随之变化）",
            ],
        },
        "plan_b": {
            "desc": "仅设 HIS_SOURCE.canonical_system_code='HIS'，数据不动",
            "update_rows": 1,
            "note": "生产代码按 system_code 精确匹配，方案乙单独执行不改善 AI 查询，须另做代码发版",
        },
    }
    report["tasks"]["his_identity"] = "ok"
except Exception as exc:
    his_task = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    report["tasks"]["his_identity"] = f"FAIL {type(exc).__name__}"
    STOP_REASONS.append(f"his_identity 计算失败：{exc}")
wjson("t2_his_identity_plans.json", his_task)

# ================================================================ 任务 2：NULL 端点补齐预览
try:
    nullmap = json.load(open(IN / "null_system_relations_map.json", encoding="utf-8"))
    fix_rows, skip_rows = [], []
    for m in nullmap["relations"]:
        base = {"relation_id": m["relation_id"], "from_table": m["from_table"], "to_table": m["to_table"]}
        if m["match_class"] == "deterministic_exact" and len(m["from_candidates"]) == 1 \
                and len(m["to_candidates"]) == 1:
            f, t = m["from_candidates"][0], m["to_candidates"][0]
            fix_rows.append({**base,
                             "set_from_system_code": f["system_code"],
                             "set_from_source_code": f["source_code"],
                             "set_from_namespace_name": f["namespace_name"],
                             "set_from_schema_name": f["schema_name"],
                             "set_from_table_name": f["table_name"],
                             "set_to_system_code": t["system_code"],
                             "set_to_source_code": t["source_code"],
                             "set_to_namespace_name": t["namespace_name"],
                             "set_to_schema_name": t["schema_name"],
                             "set_to_table_name": t["table_name"]})
        else:
            skip_rows.append({**base, "match_class": m["match_class"],
                              "from_candidates": json.dumps(m["from_candidates"], ensure_ascii=False),
                              "to_candidates": json.dumps(m["to_candidates"], ensure_ascii=False)})
    wcsv("t2_null_relations_fix.csv",
         ["relation_id", "from_table", "to_table", "set_from_system_code", "set_from_source_code",
          "set_from_namespace_name", "set_from_schema_name", "set_from_table_name",
          "set_to_system_code", "set_to_source_code", "set_to_namespace_name",
          "set_to_schema_name", "set_to_table_name"], fix_rows)
    wcsv("skipped_null_relations.csv",
         ["relation_id", "from_table", "to_table", "match_class", "from_candidates", "to_candidates"],
         skip_rows)
    null_task = {"fixable_deterministic_exact": len(fix_rows), "skipped": len(skip_rows)}
    report["tasks"]["null_relations"] = "ok"
except Exception as exc:
    null_task = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    report["tasks"]["null_relations"] = f"FAIL {type(exc).__name__}"
    STOP_REASONS.append(f"null_relations 计算失败：{exc}")

# ================================================================ 任务 3：元数据差量
# ---- 3.0 规则常量（照抄 build_r188_package_and_import.py::_apply_platform_exclusions 名单口径）
SAMPLE_SCHEMAS = {"SCOTT", "HR", "IX", "OE", "PM", "SH", "BI"}          # §0.4-4 Oracle 示例
EXCLUDE_SYSTEM_SCHEMA = {("EMERGENCY_CLINIC", "MEDCOMM")}                # 188 规则 A
R205_EXCLUDE_SOURCES = {                                                  # 计划点名不导入源
    "hisbase_oracle_10_10_10_14", "bloodnew_sqlserver_10_10_8_7",
    "ultrasound_endoscopy_sqlserver_10_10_10_161", "hrp_10_10_10_23",
    "outpatient_mysql_10_10_8_161",
}
R205_SCHEMA_BLOCKLIST = re.compile(
    r"^(OGG|CDC|TMP|DB4AI|DBE_.*|DBMS_.*|SYS|FINEDB1|FINEDB2|PORTAL_SSO|"
    r"FINE_.*|SMP_.*|QRTZ_.*|FXJCPT|JHEMR|TJJKHLYY|ZHBF|BEEPAT)$", re.IGNORECASE)
SOURCE_SCHEMA_WHITELIST = {                                              # schema 级白名单（计划点名）
    "his_source_10_10_10_15": {"COMM", "MEDREC", "LAB", "DRUG_USER", "PHARMACY", "MEDADM",
                               "INPBILL", "ORDADM", "EXAM", "OUTPADM", "OUTPBILL", "INPADM",
                               "OUTPDOCT", "INSURANCE", "SURGERY", "NURSING", "BLDBANK",
                               "INFECT", "FXHIS", "FXJCPT"},
    "jhemr_vastbase_10_10_8_177": {"JHEMR", "JHNIS", "REPORT", "JHCDR", "JHFILE", "FXCX"},
    "mobile_nursing_oracle_10_10_10_125": {"LUNA_MCS_SDSEY"},
}
# 新 HIS 逆向来源 2 的限定：FXHIS、FXJCPT 全量；HISUSER 只收 PLATE_EMR_PDF
FANCYHIS_HISUSER_ONLY_TABLES = {"PLATE_EMR_PDF"}

ALLOWED_OBJECT_TYPES = {"TABLE", "VIEW"}


def map_schema(rs: str, plat_schemas: dict[str, str]) -> tuple[str | None, str]:
    """r205 schema → 平台 schema 写法。返回 (mapped, rule)。三规则见 222 §3-S2.2-3。"""
    u = rs.upper()
    if u in plat_schemas:                       # ① 大小写不敏感完全相等
        return plat_schemas[u], "exact_ci"
    m = re.match(r"^[^.]+\.(dbo|DBO)$", rs)
    if m:
        if "DBO" in plat_schemas:               # ② <库>.dbo 且平台该源只有 dbo
            return plat_schemas["DBO"], "lib_dbo_to_dbo"
        if u.rsplit(".", 1)[0].upper() in plat_schemas:   # ③ <库>.dbo 且平台为 <库大写>
            return plat_schemas[u.rsplit(".", 1)[0].upper()], "lib_dbo_to_lib"
    return None, "no_match"


def load_csv_dicts(p: Path) -> list[dict]:
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


src_diff: list[dict] = []
schema_map_rows: list[dict] = []
conflict_rows: list[dict] = []
new_schema_rows: list[dict] = []
insert_preview: list[dict] = []
per_source_counts: dict[str, dict] = {}

# ---- 来源 1：本地资产包 6 表 222 列 → HIS / his_source_10_10_10_15
try:
    pkg_tables = load_csv_dicts(IN / "tables.csv")
    pkg_cols = load_csv_dicts(IN / "columns.csv")
    tgt_sys, tgt_src = "HIS", "his_source_10_10_10_15"
    srv_tables = {(r["schema"].strip().upper(), r["table"].strip().upper())
                  for r in load_csv_dicts(IN / "tables.csv")}
    plat_key_stripped = {((t["schema_name"] or "").strip().upper(), (t["table_name"] or "").strip().upper())
                         for t in tables_all}
    local_tabs = {(r["schema"].strip(), r["table"].strip()) for r in pkg_tables}
    diff1 = json.load(open(OUT / "local_vs_server_diff.json", encoding="utf-8")) \
        if (OUT / "local_vs_server_diff.json").exists() else None
    # 直接对平台现算：本地有、平台无的 (schema,table)（双端 strip 防尾部空格表如 FXJCPT_ESB_BS25016 误判回灌）
    only_local = sorted(t for t in local_tabs
                        if (t[0].upper(), t[1].upper()) not in plat_key_stripped)
    cols_by_tab: dict[tuple, list[dict]] = defaultdict(list)
    for c in pkg_cols:
        cols_by_tab[(c["schema"].strip(), c["table"].strip())].append(c)
    n_t = n_c = 0
    for sch, tab in only_local:
        n_t += 1
        for c in cols_by_tab.get((sch, tab), []):
            n_c += 1
            insert_preview.append({"source_kind": "pkg", "system_code": tgt_sys,
                                   "source_code": tgt_src, "schema_name": sch,
                                   "table_name": tab, "column_name": c["column"],
                                   "column_id": c.get("column_id"), "data_type": c.get("data_type")})
        insert_preview.append({"source_kind": "pkg", "system_code": tgt_sys,
                               "source_code": tgt_src, "schema_name": sch, "table_name": tab,
                               "column_name": None, "column_id": None, "data_type": None})
    per_source_counts["来源1_资产包"] = {
        "mapped_schema_count": len({s for s, _ in only_local}),
        "new_tables": n_t, "new_columns": n_c, "fill_tables": 0, "fill_columns": 0,
        "conflict_skipped": 0, "unmapped_new_schemas": 0,
    }
    report["tasks"]["metadata_source1"] = "ok"
except Exception as exc:
    per_source_counts["来源1_资产包"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    report["tasks"]["metadata_source1"] = f"FAIL {type(exc).__name__}"
    STOP_REASONS.append(f"来源1 差量失败：{exc}")

# ---- 来源 2：fancyhis live（FXHIS/FXJCPT 全量 + HISUSER 只 PLATE_EMR_PDF）
# 口径修正（T2 首跑红线归因）：来源 2 处理过的对象记 seen，来源 3 跳过（222 计划：
# "来源 2 优先于来源 3（带注释）"）；无列视图不导入（导入即制造 0 列表），列 views_pending。
SEEN_BY_SOURCE2: set[tuple[str, str]] = set()
views_pending_rows: list[dict] = []
try:
    fj = json.load(open(IN / "fancyhis_src_live_metadata_20261028.json", encoding="utf-8"))
    tgt_sys, tgt_src = "HIS", "his_source_10_10_10_15"
    cnt = {"mapped_schema_count": 2, "new_tables": 0, "new_columns": 0,
           "fill_tables": 0, "fill_columns": 0, "conflict_skipped": 0, "unmapped_new_schemas": 0,
           "views_pending_no_columns": 0}
    owner_meta = {"FXHIS": "FXHIS", "FXJCPT": "FXJCPT"}
    for owner in ("FXHIS", "FXJCPT", "HISUSER"):
        owners = fj.get("owners", {}).get(owner) or {}
        tabs = owners.get("tables") or {}
        views = (fj.get("views", {}) or {}).get(owner) or []
        for tname, tmeta in sorted(tabs.items()):
            if owner == "HISUSER" and tname.upper() not in FANCYHIS_HISUSER_ONLY_TABLES:
                continue
            plat_row = plat_key.get((owner.upper(), tname.upper()))
            if plat_row and (plat_row["source_code"] or "") != tgt_src:
                cnt["conflict_skipped"] += 1
                conflict_rows.append({"source_kind": "fancyhis", "schema": owner,
                                      "table": tname, "owned_by": plat_row["system_code"]})
                continue
            if plat_row and (plat_row["source_code"] or "") == tgt_src:
                # 补缺失列（含注释）
                existing = plat_cols.get((tgt_src, owner.upper(), tname.upper()), set())
                colmap = tmeta.get("columns") or {}
                fill = 0
                for cname, cmeta in sorted(colmap.items()):
                    if cname.strip().upper() not in existing:
                        fill += 1
                        cnt["fill_columns"] += 1
                        insert_preview.append({
                            "source_kind": "fancyhis", "system_code": tgt_sys,
                            "source_code": tgt_src, "schema_name": owner, "table_name": tname,
                            "column_name": cname, "column_id": None,
                            "data_type": cmeta.get("type"),
                            "comment": cmeta.get("comment")})
                if fill:
                    cnt["fill_tables"] += 1
                continue
            # 平台无此表 → 新表（表名记 seen，来源 3 不再重复计）
            if owner.upper() in SAMPLE_SCHEMAS or R205_SCHEMA_BLOCKLIST.match(owner.upper()):
                continue
            SEEN_BY_SOURCE2.add((owner.upper(), tname.upper()))
            cnt["new_tables"] += 1
            insert_preview.append({"source_kind": "fancyhis", "system_code": tgt_sys,
                                   "source_code": tgt_src, "schema_name": owner,
                                   "table_name": tname, "column_name": None,
                                   "column_id": None, "data_type": None,
                                   "comment": tmeta.get("comment"),
                                   "is_view": False, "row_count_stats": tmeta.get("num_rows")})
            for cname, cmeta in sorted((tmeta.get("columns") or {}).items()):
                cnt["new_columns"] += 1
                insert_preview.append({"source_kind": "fancyhis", "system_code": tgt_sys,
                                       "source_code": tgt_src, "schema_name": owner,
                                       "table_name": tname, "column_name": cname,
                                       "column_id": None, "data_type": cmeta.get("type"),
                                       "comment": cmeta.get("comment")})
        for vname in views:
            if owner == "HISUSER":
                continue   # HISUSER 只收 PLATE_EMR_PDF
            v = str(vname)
            if plat_key.get((owner.upper(), v.upper())):
                continue
            SEEN_BY_SOURCE2.add((owner.upper(), v.upper()))
            # 无列视图不导入：导入即制造 0 列表（T2 首跑红线归因），列待定清单
            cnt["views_pending_no_columns"] += 1
            views_pending_rows.append({"system_code": tgt_sys, "source_code": tgt_src,
                                       "schema_name": owner, "view_name": v,
                                       "reason": "无列元数据（fancyhis views 仅名字），本批不导入"})
    per_source_counts["来源2_fancyhis"] = cnt
    report["tasks"]["metadata_source2"] = "ok"
except Exception as exc:
    per_source_counts["来源2_fancyhis"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    report["tasks"]["metadata_source2"] = f"FAIL {type(exc).__name__}"
    STOP_REASONS.append(f"来源2 差量失败：{exc}")

# ---- 来源 3：r205 各源
try:
    r205_root = IN / "r205_sources"
    src_dirs = sorted(p for p in r205_root.iterdir() if p.is_dir()) if r205_root.exists() else []
    for sdir in src_dirs:
        src_name = sdir.name
        if src_name in R205_EXCLUDE_SOURCES:
            per_source_counts[f"r205:{src_name}"] = {"skipped": "计划点名不导入源"}
            continue
        src_row = src_by_code.get(src_name)
        if src_row is None:
            per_source_counts[f"r205:{src_name}"] = {"skipped": f"平台无 source_code={src_name}"}
            continue
        tgt_sys = src_row["system_code"]
        objs_p, cols_p = sdir / "objects.csv", sdir / "columns.csv"
        if not objs_p.exists() or not cols_p.exists():
            per_source_counts[f"r205:{src_name}"] = {"skipped": "缺 objects/columns.csv"}
            continue
        objs = load_csv_dicts(objs_p)
        cols = load_csv_dicts(cols_p)
        plat_schemas = {}
        for t in tables_all:
            if (t["source_code"] or "") == src_name:
                plat_schemas[(t["schema_name"] or "").upper()] = t["schema_name"]
        cnt = {"platform_schemas": len(plat_schemas), "mapped_schema_count": 0,
               "new_tables": 0, "new_columns": 0, "fill_tables": 0, "fill_columns": 0,
               "conflict_skipped": 0, "unmapped_new_schemas": 0,
               "excluded_sample_dup_objects": 0, "excluded_blocklist_rows": 0,
               "dedup_by_source2": 0, "views_pending_no_columns": 0,
               "objects_total": len(objs), "columns_total": len(cols)}
        # 188 规则 B：跨 r205 schema 重复的 (UPPER(schema),UPPER(obj)) 且 schema∈示例集合 → 排除（基于去重前原始 objs 判定）
        dup_keys = {k for k, n in Counter(
            (o["schema"].upper(), o["object_name"].upper()) for o in objs).items() if n > 1}
        sample_dups = {k for k in dup_keys if k[0] in SAMPLE_SCHEMAS}
        cnt["excluded_sample_dup_objects"] = len(sample_dups)
        r205_by_schema: dict[str, list[dict]] = defaultdict(list)
        seen_objs: set[tuple[str, str]] = set()
        for o in objs:
            if (o["object_type"] or "").upper() not in ALLOWED_OBJECT_TYPES:
                continue
            ok = (o["schema"].upper(), o["object_name"].upper())
            if ok in seen_objs:
                continue
            seen_objs.add(ok)
            r205_by_schema[o["schema"]].append(o)
        cols_by_st: dict[tuple, list[dict]] = defaultdict(list)
        seen_cols: set[tuple[str, str, str]] = set()
        for c in cols:
            cu = (c["column_name"] or "").strip().upper()
            ck = (c["schema"].upper(), c["table_name"].upper(), cu)
            if ck in seen_cols:
                continue
            seen_cols.add(ck)
            cols_by_st[(c["schema"].upper(), c["table_name"].upper())].append(c)
        whitelist = SOURCE_SCHEMA_WHITELIST.get(src_name)
        for rs in sorted(r205_by_schema):
            mapped, rule = map_schema(rs, plat_schemas)
            if mapped is None:
                if (tgt_sys, rs.upper()) in EXCLUDE_SYSTEM_SCHEMA \
                        or rs.upper() in SAMPLE_SCHEMAS \
                        or R205_SCHEMA_BLOCKLIST.match(rs.upper()):
                    cnt["excluded_blocklist_rows"] += len(r205_by_schema[rs])
                    continue
                cnt["unmapped_new_schemas"] += 1
                new_schema_rows.append({"source_code": src_name, "system_code": tgt_sys,
                                        "r205_schema": rs, "object_count": len(r205_by_schema[rs])})
                continue
            if whitelist and mapped.upper() not in whitelist:
                cnt["excluded_blocklist_rows"] += len(r205_by_schema[rs])
                schema_map_rows.append({"source_code": src_name, "r205_schema": rs,
                                        "platform_schema": mapped, "rule": rule,
                                        "action": "excluded_by_whitelist"})
                continue
            cnt["mapped_schema_count"] += 1
            schema_map_rows.append({"source_code": src_name, "r205_schema": rs,
                                    "platform_schema": mapped, "rule": rule, "action": "map"})
            plat_in_src = plat_by_src.get((src_name, mapped.upper()), {})
            for o in r205_by_schema[rs]:
                if (o["object_type"] or "").upper() not in ALLOWED_OBJECT_TYPES:
                    continue
                oname = o["object_name"]
                if (rs.upper(), oname.upper()) in sample_dups:
                    continue
                if (rs.upper(), oname.upper()) in SEEN_BY_SOURCE2:
                    cnt["dedup_by_source2"] += 1   # 来源 2 已覆盖（同源同对象，带注释优先）
                    continue
                plat_row = plat_key.get((mapped.upper(), oname.upper()))
                if plat_row and (plat_row["source_code"] or "") != src_name:
                    cnt["conflict_skipped"] += 1
                    conflict_rows.append({"source_kind": f"r205:{src_name}", "schema": mapped,
                                          "table": oname, "owned_by": plat_row["system_code"]})
                    continue
                r205_cols = cols_by_st.get((rs.upper(), oname.upper()), [])
                if plat_row:   # 本源已有表 → 只补缺失列
                    existing = plat_cols.get((src_name, mapped.upper(), oname.upper()), set())
                    fill = 0
                    for c in r205_cols:
                        cu = (c["column_name"] or "").strip().upper()
                        if cu and cu not in existing:
                            fill += 1
                            cnt["fill_columns"] += 1
                            insert_preview.append({
                                "source_kind": f"r205:{src_name}", "system_code": tgt_sys,
                                "source_code": src_name, "schema_name": mapped,
                                "table_name": oname, "column_name": c["column_name"],
                                "column_id": c.get("position"), "data_type": c.get("data_type"),
                                "comment": None})
                    if fill:
                        cnt["fill_tables"] += 1
                else:          # 新表（平台 schema 写法 + r205 表名；candidate/r222-t2-r205）
                    is_view = (o["object_type"] or "").upper() == "VIEW"
                    if is_view and not r205_cols:
                        # 无列视图不导入：导入即制造 0 列表（T2 首跑红线归因）
                        cnt["views_pending_no_columns"] += 1
                        views_pending_rows.append({
                            "system_code": tgt_sys, "source_code": src_name,
                            "schema_name": mapped, "view_name": oname,
                            "reason": "r205 VIEW 无 columns.csv 行，本批不导入"})
                        continue
                    cnt["new_tables"] += 1
                    insert_preview.append({
                        "source_kind": f"r205:{src_name}", "system_code": tgt_sys,
                        "source_code": src_name, "schema_name": mapped, "table_name": oname,
                        "column_name": None, "column_id": None,
                        "data_type": None, "is_view": (o["object_type"] or "").upper() == "VIEW"})
                    for c in r205_cols:
                        cnt["new_columns"] += 1
                        insert_preview.append({
                            "source_kind": f"r205:{src_name}", "system_code": tgt_sys,
                            "source_code": src_name, "schema_name": mapped,
                            "table_name": oname, "column_name": c["column_name"],
                            "column_id": c.get("position"), "data_type": c.get("data_type"),
                            "comment": None})
        per_source_counts[f"r205:{src_name}"] = cnt
    report["tasks"]["metadata_source3"] = "ok"
except Exception as exc:
    report["tasks"]["metadata_source3"] = f"FAIL {type(exc).__name__}"
    STOP_REASONS.append(f"来源3 差量失败：{exc}")

wcsv("t2_schema_name_map.csv",
     ["source_code", "r205_schema", "platform_schema", "rule", "action"], schema_map_rows)
wcsv("t2_conflicts.csv", ["source_kind", "schema", "table", "owned_by"], conflict_rows)
wcsv("t2_new_schemas_not_imported.csv",
     ["source_code", "system_code", "r205_schema", "object_count"], new_schema_rows)
wcsv("t2_insert_preview.csv",
     ["source_kind", "system_code", "source_code", "schema_name", "table_name",
      "column_name", "column_id", "data_type", "comment", "is_view", "row_count_stats"],
     insert_preview)
wcsv("t2_views_pending_no_columns.csv",
     ["system_code", "source_code", "schema_name", "view_name", "reason"], views_pending_rows)

# 红线：任一源新表数 > 平台该源现有表数 30%，或冲突 > 100
platform_tables_by_src = Counter((t["source_code"] or "") for t in tables_all)
redline_rows = []
for src_key, c in per_source_counts.items():
    if not isinstance(c, dict) or "new_tables" not in c:
        continue
    m = re.match(r"r205:(.+)", src_key)
    src_code = m.group(1) if m else ("his_source_10_10_10_15" if "来源" in src_key else None)
    base = platform_tables_by_src.get(src_code, 0) if src_code else 0
    limit = max(1, int(base * 0.3))
    if base and c["new_tables"] > limit:
        STOP_REASONS.append(f"红线：{src_key} 新表 {c['new_tables']} > 平台 {src_code} 现有 {base} 的 30%")
    redline_rows.append({"source": src_key, "new_tables": c["new_tables"],
                         "platform_existing": base, "limit_30pct": limit,
                         "over": bool(base and c["new_tables"] > limit)})
if sum(1 for r in conflict_rows) > 100:
    STOP_REASONS.append(f"红线：冲突 {len(conflict_rows)} > 100")
wjson("t2_redline_check.json", {"rows": redline_rows, "conflict_total": len(conflict_rows)})

# ================================================================ 任务 4：column_count 重算
try:
    plan_sql = q_ro("""
        SELECT count(*) AS n FROM asset.asset_tables t
        JOIN (SELECT schema_name, table_name, count(*) AS cnt
              FROM asset.asset_columns GROUP BY 1, 2) c
          ON t.schema_name = c.schema_name AND t.table_name = c.table_name
        WHERE COALESCE(t.column_count, -1) <> c.cnt""")[0]["n"]
    four_key = q_ro("""
        WITH c AS (
            SELECT coalesce(system_code,'') AS sc, coalesce(source_code,'') AS scd,
                   schema_name, table_name, count(*)::int AS cnt
            FROM asset.asset_columns
            GROUP BY 1, 2, 3, 4
        )
        SELECT count(*) AS n FROM asset.asset_tables t
        LEFT JOIN c
          ON coalesce(t.system_code,'') = c.sc AND coalesce(t.source_code,'') = c.scd
         AND t.schema_name = c.schema_name AND t.table_name = c.table_name
        WHERE COALESCE(t.column_count, -1) <> COALESCE(c.cnt, 0)""")[0]["n"]
    colcnt_task = {
        "plan_sql_rows": int(plan_sql),
        "four_key_rows": int(four_key),
        "note": ("计划原 SQL 按 (schema,table) 二键分组——LIS/ECG 共用 dbo 时会把 LIS 列数算到 ECG 同名表；"
                 "修正版采用 LEFT JOIN 四键（含实际 0 列与 NULL 漂移全量重算），本行数为其影响预估"),
    }
    report["tasks"]["column_count"] = "ok"
except Exception as exc:
    colcnt_task = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    report["tasks"]["column_count"] = f"FAIL {type(exc).__name__}"
    STOP_REASONS.append(f"column_count 计算失败：{exc}")

# ================================================================ 汇总
summary = {
    "generated_at": NOW,
    "mode": "dry-run",
    "tasks": report["tasks"],
    "his_identity": {"assert_overlap": his_task.get("vd_key_overlap"),
                     "plan_a_total_rows": his_task.get("plan_a", {}).get("update_rows_total"),
                     "plan_b_rows": 1},
    "null_relations": null_task,
    "metadata_per_source": per_source_counts,
    "metadata_totals": {
        "new_tables": sum(c.get("new_tables", 0) for c in per_source_counts.values() if isinstance(c, dict)),
        "new_columns": sum(c.get("new_columns", 0) for c in per_source_counts.values() if isinstance(c, dict)),
        "fill_columns": sum(c.get("fill_columns", 0) for c in per_source_counts.values() if isinstance(c, dict)),
        "conflict_skipped": sum(c.get("conflict_skipped", 0) for c in per_source_counts.values() if isinstance(c, dict)),
        "unmapped_new_schemas": sum(c.get("unmapped_new_schemas", 0) for c in per_source_counts.values() if isinstance(c, dict)),
    },
    "column_count": colcnt_task,
    "zero_col_projection": {
        "note": "0 列表预计减少数 = 补列表(已有表补列后不再为0列的部分，按 fill_tables 汇总) + 新表本身带列不入 0 列口径",
        "fill_tables_total": sum(c.get("fill_tables", 0) for c in per_source_counts.values() if isinstance(c, dict)),
    },
    "stop_reasons": STOP_REASONS,
    "stop": bool(STOP_REASONS),
}
wjson("dry_run_summary.json", summary)

md = ["# 222 T2 Dry-Run 报告（" + NOW[:10] + "，只读，未写库）", ""]
md.append(f"**stop={summary['stop']}**" + ("" if not STOP_REASONS else "，原因：" + "；".join(STOP_REASONS)))
md.append("")
md.append("## 1. HIS 身份方案（2B 由用户二选一）")
md.append(f"- 值域键重合断言：overlap={his_task.get('vd_key_overlap')}（须为 0）")
pa = his_task.get("plan_a", {}).get("update_rows", {})
md.append(f"- **方案甲（推荐）** 总影响行数 {his_task.get('plan_a', {}).get('update_rows_total')}：" +
          "、".join(f"{k}={v}" for k, v in pa.items()))
md.append("- 方案乙：仅 canonical 1 行（单独执行不改善 AI 查询，须另发版）")
md.append("")
md.append(f"## 2. NULL 端点补齐：deterministic_exact 可补 {null_task.get('fixable_deterministic_exact')} 条"
          f"；skipped {null_task.get('skipped')} 条（ambiguous/unmapped 不猜）")
md.append("")
md.append("## 3. 元数据差量（只增不删）")
md.append("| 来源 | 映射schema | 新表 | 新列 | 补列表 | 补列 | 冲突跳过 | 新schema未导入 |")
md.append("|---|---|---|---|---|---|---|---|")
for k, c in per_source_counts.items():
    if isinstance(c, dict) and "new_tables" in c:
        md.append(f"| {k} | {c.get('mapped_schema_count','—')} | {c.get('new_tables',0)} | "
                  f"{c.get('new_columns',0)} | {c.get('fill_tables',0)} | {c.get('fill_columns',0)} | "
                  f"{c.get('conflict_skipped',0)} | {c.get('unmapped_new_schemas',0)} |")
    elif isinstance(c, dict):
        md.append(f"| {k} | {c} |")
t = summary["metadata_totals"]
md.append(f"- 合计：新表 {t['new_tables']} / 新列 {t['new_columns']} / 补列 {t['fill_columns']} / "
          f"冲突 {t['conflict_skipped']} / 新 schema 未导入 {t['unmapped_new_schemas']}")
md.append(f"- 0 列表预计减少：已有表补列覆盖 {summary['zero_col_projection']['fill_tables_total']} 张"
          f"（column_count 现状 NULL 13,644 + 0 共 294，见 T1）")
md.append("")
md.append(f"## 4. column_count 重算：计划原 SQL 影响 {colcnt_task.get('plan_sql_rows')} 行；"
          f"四键修正版影响 {colcnt_task.get('four_key_rows')} 行（2B 建议用四键版，原因见 summary）")
md.append("")
md.append("## 副作用说明")
md.append("- 新增表/列不会自动有安全分级（210 号分类）：完成分级前按平台策略可能被拒绝导出；是否补跑分类候选由用户决定。")
md.append("- 新表 include_status='candidate'、source='r222-t2-r205'；新列注释仅来源 2（fancyhis live）带，r205 列注释留空。")
md.append("- 文档联动（若 2B 选方案甲）：见 t2_his_identity_plans.json plan_a.doc_sync_list。")
wtxt("dry_run_report.md", "\n".join(md) + "\n")
print("[DONE] stop=", summary["stop"], "reasons=", STOP_REASONS)
sys.exit(0)

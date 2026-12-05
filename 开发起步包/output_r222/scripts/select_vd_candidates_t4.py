# -*- coding: utf-8 -*-
"""222 T4-S4.1 值域候选列静态筛选·第二批 7 系统（容器内执行，只读平台 PG，免批）。

复用 select_vd_candidates.py（T3-S3.1）逻辑，按 222 §5-S4.1 特例扩展：
  - 顺序：DATA_CENTER → EMERGENCY_CLINIC → DRG → CORE2DB → PACS_SOURCE →
          MEDICAL_RECORD_MGMT → LIS_SOURCE；
  - 每系统 ≤100 列，DATA_CENTER ≤80 列；
  - DATA_CENTER：重点 BL/SM/YDHL/CDA schema 加分；**HIS.* 镜像列已由 HIS/HIS_SOURCE
    值域覆盖的不采**（同口径不在两系统各一套）；
  - EMERGENCY_CLINIC：排除 MEDCOMM、SCOTT schema；重点分诊级别/去向/抢救/绿色通道加分；
  - DRG：排除 tmp schema；
  - PACS_SOURCE：只 gecris schema；CORE2DB：只 CORE2DB schema；
  - MEDICAL_RECORD_MGMT：只 YCYL、MEDICALRECORD schema；跳过 YCYL.T_SAOMIAO；
    重点归档/质控/借阅/编码状态加分；
  - LIS_SOURCE：黑名单三表（lab_instrdata/lab_result/turnover_temp）跳过；
    重点检验申请/报告状态、标本类型、急诊/危急值标志与字典表加分。

输出 /tmp/r222/out/t4_candidates_<SYS>.json + t4_candidates_summary.json。
不连业务源库；不打印凭据；无患者明细。
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import engine  # noqa: E402

OUT = Path("/tmp/r222/out")
OUT.mkdir(parents=True, exist_ok=True)
NOW = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

SYSTEMS = ["DATA_CENTER", "EMERGENCY_CLINIC", "DRG", "CORE2DB",
           "PACS_SOURCE", "MEDICAL_RECORD_MGMT", "LIS_SOURCE"]
LIMITS = {"DATA_CENTER": 80}
DEFAULT_LIMIT = 100

KEYWORDS = {"TYPE", "STATUS", "FLAG", "CLASS", "KIND", "STATE", "LEVEL", "SEX",
            "CATEGORY", "INDICATOR", "SIGN", "GRADE", "MODE", "RESULT", "DISPOSITION"}
SENSITIVE_WORDS = {"NAME", "PHONE", "TEL", "MOBILE", "ADDR", "ADDRESS", "IDCARD", "SFZ", "CERT",
                   "PWD", "PASSWORD", "TOKEN", "SECRET", "MEMO", "REMARK", "NOTE", "CONTENT",
                   "XML", "HTML", "CLOB", "BLOB", "TEXT", "JSON", "URL", "IP", "MAC", "CARD"}
SENSITIVE_EQUAL = {"PATIENT_ID", "VISIT_ID", "INP_NO", "OUTP_NO", "ID_NO"}
CN_SENSITIVE = ("姓名", "电话", "身份证", "地址", "住址")
BIG_TYPES = re.compile(r"(CLOB|BLOB|TEXT|NTEXT|IMAGE|JSON|BYTEA|BINARY|GEOMETRY|GEOGRAPHY|XML)", re.I)
CHAR_TYPES = re.compile(r"(CHAR|VARCHAR|VARCHAR2|NVARCHAR|STRING)", re.I)
INT_TYPES = re.compile(r"(SMALLINT|TINYINT|MEDIUMINT|INTEGER|INT|NUMBER|NUMERIC|BIGINT|BIT|BOOL|BOOLEAN)", re.I)
TABLE_EXCLUDE = re.compile(r"(_BAK|_OLD|_TMP|_TEMP|_LOG|TEST|BACKUP|\d{6,8})$", re.I)
DICT_TABLE = re.compile(r"(^DICT_|_DICT$|^SYS_.*DICT$|DICTIONARY)", re.I)

BLACKLIST_TABS = {   # schema UPPER → 表名 UPPER（本批相关）
    "LIS_SOURCE": ({"DBO"}, {"LAB_INSTRDATA", "LAB_RESULT", "TURNOVER_TEMP"}),
    "MEDICAL_RECORD_MGMT": ({"YCYL"}, {"T_SAOMIAO"}),
}
SCHEMA_WHITELIST = {   # 硬过滤：只采这些 schema
    "CORE2DB": {"CORE2DB"},
    "PACS_SOURCE": {"GECRIS"},
    "MEDICAL_RECORD_MGMT": {"YCYL", "MEDICALRECORD"},
}
SCHEMA_EXCLUDE = {
    "EMERGENCY_CLINIC": {"MEDCOMM", "SCOTT"},
    "DRG": {"TMP"},
}
SCHEMA_FOCUS = {   # 加分（优先级提升）
    "DATA_CENTER": {"BL", "SM", "YDHL", "CDA"},
}
TABLE_FOCUS_WORDS = {   # 表名或列中文名命中即加分（§5 特例重点）
    "EMERGENCY_CLINIC": ("TRIAGE", "DESTINATION", "RESUS", "GREEN", "分诊", "去向", "抢救", "绿色通道"),
    "MEDICAL_RECORD_MGMT": ("ARCHIVE", "QUALIT", "BORROW", "CODING", "归档", "质控", "借阅", "编码"),
    "LIS_SOURCE": ("APPLY", "REPORT", "SPECIMEN", "SAMPLE", "URGENT", "CRITICAL", "申请", "报告", "标本", "急诊", "危急"),
}
# T4 特例：ODS HIS.* 镜像列已由 HIS/HIS_SOURCE 值域覆盖的不采
ODS_COVERED_SYSTEMS = {"DATA_CENTER"}


def split_words(name: str) -> set[str]:
    out = set()
    for p in re.split(r"[_\s]+", name.upper()):
        out.update(x for x in re.findall(r"[A-Z]+|[0-9]+", p) if x)
    return out


def parse_rows(v):
    if v is None:
        return None
    m = re.search(r"\d+", str(v).replace(",", ""))
    return int(m.group()) if m else None


def q_ro(sql: str, params: dict | None = None):
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        return conn.execute(text(sql), params or {}).mappings().all()


print("[1/3] loading platform snapshots (read-only) ...")
sys_list = ",".join(f"'{s}'" for s in SYSTEMS)
tables = q_ro(f"""
    SELECT system_code, source_code, schema_name, table_name, include_status, row_count_stats
    FROM asset.asset_tables
    WHERE system_code IN ({sys_list})
      AND schema_name IS NOT NULL AND table_name IS NOT NULL""")
cols = q_ro(f"""
    SELECT system_code, source_code, schema_name, table_name, column_name,
           data_type, length, is_sensitive, column_name_cn
    FROM asset.asset_columns
    WHERE system_code IN ({sys_list})
      AND schema_name IS NOT NULL AND table_name IS NOT NULL AND column_name IS NOT NULL""")
rels = q_ro(f"""
    SELECT DISTINCT from_system_code AS sysc, from_schema_name AS sch, from_table_name AS tab
    FROM asset.asset_relations WHERE from_system_code IN ({sys_list})
    UNION
    SELECT DISTINCT to_system_code AS sysc, to_schema_name AS sch, to_table_name AS tab
    FROM asset.asset_relations WHERE to_system_code IN ({sys_list})""")
existing_vd = q_ro(f"""
    SELECT DISTINCT system_code, schema_name, table_name, column_name
    FROM asset.asset_column_value_domains
    WHERE system_code IN ({sys_list})""")
covered = q_ro("""
    SELECT DISTINCT upper(table_name) AS tab, upper(column_name) AS col
    FROM asset.asset_column_value_domains
    WHERE system_code IN ('HIS', 'HIS_SOURCE') AND schema_name IS NOT NULL""")
print(f"    tables={len(tables)} cols={len(cols)} rel_endpoints={len(rels)} "
      f"existing_vd_cols={len(existing_vd)} his_covered_keys={len(covered)}")

rel_tables = {(r["sysc"], (r["sch"] or "").upper(), (r["tab"] or "").upper()) for r in rels}
vd_cols = {(v["system_code"], (v["schema_name"] or "").upper(), (v["table_name"] or "").upper(),
            (v["column_name"] or "").upper()) for v in existing_vd}
# ODS HIS.* 镜像覆盖判定按 (表名, 列名)：值域键的 schema 是源端 owner（EXAM/COMM 等），
# 与 ODS 镜像 schema 'HIS' 永不相等，三键全等会恒 0 命中（首跑实证），故按计划意图用二键
covered_keys = {(c["tab"], c["col"]) for c in covered}
cols_by_tab: dict[tuple, list[dict]] = defaultdict(list)
for c in cols:
    cols_by_tab[(c["system_code"], c["schema_name"], c["table_name"])].append(dict(c))

print("[2/3] screening candidates ...")
summary_all = {}
for sysc in SYSTEMS:
    limit = LIMITS.get(sysc, DEFAULT_LIMIT)
    sys_tabs = [t for t in tables if t["system_code"] == sysc]
    wl_schemas = SCHEMA_WHITELIST.get(sysc)
    ex_schemas = SCHEMA_EXCLUDE.get(sysc, set())
    focus_schemas = SCHEMA_FOCUS.get(sysc, set())
    bl_schemas, bl_tabs = BLACKLIST_TABS.get(sysc, (set(), set()))
    focus_words = TABLE_FOCUS_WORDS.get(sysc, ())
    cands: list[dict] = []
    excluded_stat: dict[str, int] = defaultdict(int)
    ods_covered_skip = 0
    for t in sys_tabs:
        sch_u = (t["schema_name"] or "").upper()
        tab_u = (t["table_name"] or "").upper()
        if wl_schemas and sch_u not in wl_schemas:
            excluded_stat["schema_not_in_whitelist"] += 1
            continue
        if sch_u in ex_schemas:
            excluded_stat["schema_excluded"] += 1
            continue
        if tab_u in bl_tabs and (not bl_schemas or sch_u in bl_schemas):
            excluded_stat["blacklist"] += 1
            continue
        if (t["include_status"] or "").startswith("excluded"):
            excluded_stat["include_excluded"] += 1
            continue
        if TABLE_EXCLUDE.search(tab_u):
            excluded_stat["table_name_pattern"] += 1
            continue
        rows = parse_rows(t["row_count_stats"])
        if rows is not None and rows >= 5_000_000:
            excluded_stat["tier_c_rows"] += 1
            continue
        in_rel = (sysc, sch_u, tab_u) in rel_tables
        dict_tab = bool(DICT_TABLE.search(tab_u))
        cn_hint = (t["table_name"] or "") + (t.get("table_name_cn") or "")
        focus_hit = any(w.upper() in tab_u or w in cn_hint for w in focus_words)
        if not (dict_tab or in_rel or focus_hit
                or (rows is not None and 10 <= rows <= 2_000_000)
                or sch_u in focus_schemas):
            excluded_stat["not_in_priority_scope"] += 1
            continue
        tier = "A" if (rows is not None and rows < 200_000) else "B"
        prio = 0 if (dict_tab or sch_u in focus_schemas) else (1 if (in_rel or focus_hit) else 2)
        for c in cols_by_tab.get((t["system_code"], t["schema_name"], t["table_name"]), []):
            cname = c["column_name"] or ""
            cu = cname.upper()
            dt = (c["data_type"] or "").upper()
            if BIG_TYPES.search(dt):
                continue
            is_char = bool(CHAR_TYPES.search(dt))
            is_int = bool(INT_TYPES.search(dt))
            if not (is_char or is_int):
                continue
            if is_char and c["length"] is not None and int(c["length"]) > 32:
                continue
            if c["is_sensitive"]:
                continue
            if cu in SENSITIVE_EQUAL:
                continue
            words = split_words(cname)
            if words & SENSITIVE_WORDS:
                continue
            cn = (c["column_name_cn"] or "") + (c.get("comment") or "")
            if any(w in (cn or "") for w in ("姓名", "电话", "身份证", "地址", "住址")):
                continue
            if not (words & KEYWORDS):
                continue
            if (sysc, sch_u, tab_u, cu) in vd_cols:
                continue
            if sysc in ODS_COVERED_SYSTEMS and sch_u == "HIS" and (tab_u, cu) in covered_keys:
                ods_covered_skip += 1
                continue   # HIS.* 镜像列已被 HIS/HIS_SOURCE 值域覆盖（按 表名+列名 判定）
            cands.append({
                "system_code": sysc, "source_code": c["source_code"],
                "schema_name": t["schema_name"], "table_name": t["table_name"],
                "column_name": cname, "data_type": dt, "length": c["length"],
                "row_count": rows, "tier": tier, "priority": prio,
                "is_dict_table": dict_tab, "in_relations": in_rel,
            })
    per_tab: dict[tuple, int] = defaultdict(int)
    cands.sort(key=lambda x: (x["priority"], -(x["row_count"] or 0),
                              x["schema_name"], x["table_name"], x["column_name"]))
    final = []
    for c in cands:
        k = (c["schema_name"], c["table_name"])
        if per_tab[k] >= 8:
            continue
        per_tab[k] += 1
        final.append(c)
        if len(final) >= limit:
            break
    tier_dist = {"A": sum(1 for c in final if c["tier"] == "A"),
                 "B": sum(1 for c in final if c["tier"] == "B")}
    doc = {
        "generated_at": NOW, "system_code": sysc, "candidate_total": len(final),
        "column_limit": limit, "tier_distribution": tier_dist,
        "excluded_stat": dict(excluded_stat),
        "ods_his_covered_skipped": ods_covered_skip if sysc in ODS_COVERED_SYSTEMS else None,
        "special_notes": {
            "schema_whitelist": sorted(wl_schemas) if wl_schemas else None,
            "schema_excluded": sorted(ex_schemas) or None,
            "blacklist_tables": sorted(bl_tabs) or None,
            "focus_schemas": sorted(focus_schemas) or None,
            "focus_words": list(focus_words) or None,
        },
        "candidates": final,
    }
    (OUT / f"t4_candidates_{sysc}.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    summary_all[sysc] = {"total": len(final), "tier": tier_dist, "limit": limit,
                         "ods_covered_skipped": ods_covered_skip if sysc in ODS_COVERED_SYSTEMS else None}
    print(f"[sys] {sysc}: candidates={len(final)}/{limit} tier={tier_dist} "
          f"ods_covered_skip={ods_covered_skip if sysc in ODS_COVERED_SYSTEMS else '-'} "
          f"excluded={dict(excluded_stat)}")

summary_all["_meta"] = {
    "generated_at": NOW,
    "note": "T4-S4.1 静态筛选；活采（含 DATA_CENTER ods_8_216 白天份额）均需用户点名批准；"
            "CDA_DICTIONARY 字典目录一条 SQL（SELECT 字典名称, COUNT(*) ... GROUP BY）列入获批后第一步",
}
(OUT / "t4_candidates_summary.json").write_text(json.dumps(summary_all, ensure_ascii=False, indent=1),
                                                encoding="utf-8")
print("[out] t4_candidates_summary.json")
print("[DONE] T4-S4.1 screening complete")

"""222 T3-S3.1 值域候选列静态筛选（容器内执行，只读平台 PG，免批）。

六系统（采集顺序）：TRANSFUSION_NEW → ADVERSE_EVENT_NEW → PATHOLOGY →
PAPERLESS_CDMS → DOCARE → MOBILE_NURSING。

筛选口径（222 §4-S3.1 + §0.3-5）：
  - 列名整词命中 {TYPE,STATUS,FLAG,CLASS,KIND,STATE,LEVEL,SEX,CATEGORY,INDICATOR,SIGN,GRADE,MODE,RESULT,DISPOSITION}
    （整词 = 按 _ 与大小写边界切词，避免子串误伤）；
  - 字符型长度 ≤32，或小整型/无长度数值型；CLOB/BLOB/TEXT/JSON 等大字段排除；
  - 敏感列整词排除（NAME/PHONE/...）+ 等值排除 PATIENT_ID/VISIT_ID/INP_NO/OUTP_NO/ID_NO
    + 中文列名含 姓名/电话/身份证/地址/住址；
  - 表名含 _BAK/_OLD/_TMP/_TEMP/_LOG/TEST/BACKUP 或日期后缀排除；黑名单表排除；
  - include_status LIKE 'excluded%' 排除；is_sensitive 列排除；
  - 已有任何值域行（confirmed/pending/conflicted）的列不重复采（含 DOCARE OPER_STATUS/EMERGENCY_INDICATOR）；
  - 每系统 ≤100 列；优先级：字典表 > 平台关系出现过的表 > 行数 10–2,000,000；
  - Tier（§0.3-3）：黑名单或行数≥500万 → C；<20万 → A；20万–500万/未知 → B（平台 row_count_stats 优先）。

输出 /tmp/r222/out/candidates_<SYS>.json（候选明细 + Tier 分布 + 特例注记）。
不连业务源库；不打印凭据；无患者明细。
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from app.core.db import engine
from sqlalchemy import text

OUT = Path("/tmp/r222/out")
OUT.mkdir(parents=True, exist_ok=True)
NOW = datetime.now(UTC).astimezone().isoformat(timespec="seconds")

SYSTEMS = ["TRANSFUSION_NEW", "ADVERSE_EVENT_NEW", "PATHOLOGY", "PAPERLESS_CDMS", "DOCARE", "MOBILE_NURSING"]

KEYWORDS = {"TYPE", "STATUS", "FLAG", "CLASS", "KIND", "STATE", "LEVEL", "SEX",
            "CATEGORY", "INDICATOR", "SIGN", "GRADE", "MODE", "RESULT", "DISPOSITION"}
SENSITIVE_WORDS = {"NAME", "PHONE", "TEL", "MOBILE", "ADDR", "ADDRESS", "IDCARD", "SFZ", "CERT",
                   "PWD", "PASSWORD", "TOKEN", "SECRET", "MEMO", "REMARK", "NOTE", "CONTENT",
                   "XML", "HTML", "CLOB", "BLOB", "TEXT", "JSON", "URL", "IP", "MAC", "CARD"}
SENSITIVE_EQUAL = {"PATIENT_ID", "VISIT_ID", "INP_NO", "OUTP_NO", "ID_NO"}
CN_SENSITIVE = ("姓名", "电话", "身份证", "地址", "住址")
BIG_TYPES = re.compile(r"(CLOB|BLOB|TEXT|NTEXT|IMAGE|JSON|BYTEA|BINARY|GEOMETRY|GEOGRAPHY|XML)", re.IGNORECASE)
CHAR_TYPES = re.compile(r"(CHAR|VARCHAR|VARCHAR2|NVARCHAR|STRING|VARCHAR_N)", re.IGNORECASE)
INT_TYPES = re.compile(r"(SMALLINT|TINYINT|MEDIUMINT|INTEGER|INT|NUMBER|NUMERIC|BIGINT|BIT|BOOL|BOOLEAN)", re.IGNORECASE)
TABLE_EXCLUDE = re.compile(r"(_BAK|_OLD|_TMP|_TEMP|_LOG|TEST|BACKUP|\d{6,8})$", re.IGNORECASE)
DICT_TABLE = re.compile(r"(^DICT_|_DICT$|^SYS_.*DICT$|DICTIONARY)", re.IGNORECASE)

# §0.3-4 黑名单（仅本批 6 系统相关项；schema/table 按平台存储写法 UPPER 匹配）
BLACKLIST = {
    ("MOBILE_NURSING",): {"MCS_DOC_FORM_RECORDS", "MCS_ASSESS_FORM_RECORD", "MCS_ORDER_SCHEDULE_PROCESS",
                          "MCS_ORDER_SCHEDULE", "MCS_PATROL_INFO", "MCS_DOC_FORM_OPERATION_LOG"},
    ("DOCARE",): {"MED_CUSTOM_DATA"},
    ("PATHOLOGY",): {"LOG"},
    ("PAPERLESS_CDMS",): {"T_MSS_SCANRECORD", "T_MSS_COLLECTLOG"},
}
BLACKLIST_SCHEMAS = {"MOBILE_NURSING": {"LUNA_MCS_SDSEY"}, "DOCARE": {"MEDSURGERY"},
                     "PATHOLOGY": {"PITAYA.DBO", "QPIS.DBO"}, "PAPERLESS_CDMS": {"CDMS"}}
# T3 特例排除（220 号：上报落地表勿当业务源）
SPECIAL_EXCLUDE = {"TRANSFUSION_NEW": {"LS_APPLY", "LS_APPLYITEM", "LS_USEBLOOD"}}
# T3 特例重点（只作加分，不作硬过滤）
SPECIAL_FOCUS = {
    "TRANSFUSION_NEW": {"DOC_APPLYSHEET", "XK_BLOODBAG", "SYS_REACTIONTYPEDICT"},
    "MOBILE_NURSING": {"INPATIENTS", "MCS_ASSESS_FORM", "MCS_DOC_FORM", "MCS_EVENT_INFO"},
}


def split_words(name: str) -> set[str]:
    parts = re.split(r"[_\s]+", name.upper())
    out = set()
    for p in parts:
        out.update(x for x in re.findall(r"[A-Z]+|[0-9]+", p) if x)
    return out


def is_dict_table(table: str) -> bool:
    return bool(DICT_TABLE.search(table.upper()))


def parse_rows(v) -> int | None:
    if v is None:
        return None
    m = re.search(r"\d+", str(v).replace(",", ""))
    return int(m.group()) if m else None


def q_ro(sql: str):
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        return conn.execute(text(sql)).mappings().all()


print("[1/4] loading platform snapshots (read-only) ...")
tables = q_ro("""
    SELECT system_code, source_code, schema_name, table_name, include_status, row_count_stats
    FROM asset.asset_tables
    WHERE system_code IN ('TRANSFUSION_NEW','ADVERSE_EVENT_NEW','PATHOLOGY',
                          'PAPERLESS_CDMS','DOCARE','MOBILE_NURSING')
      AND schema_name IS NOT NULL AND table_name IS NOT NULL""")
cols = q_ro("""
    SELECT system_code, source_code, schema_name, table_name, column_name,
           data_type, length, is_sensitive, column_name_cn
    FROM asset.asset_columns
    WHERE system_code IN ('TRANSFUSION_NEW','ADVERSE_EVENT_NEW','PATHOLOGY',
                          'PAPERLESS_CDMS','DOCARE','MOBILE_NURSING')
      AND schema_name IS NOT NULL AND table_name IS NOT NULL AND column_name IS NOT NULL""")
rels = q_ro("""
    SELECT DISTINCT from_system_code AS sysc, from_schema_name AS sch, from_table_name AS tab
    FROM asset.asset_relations WHERE from_system_code IN
        ('TRANSFUSION_NEW','ADVERSE_EVENT_NEW','PATHOLOGY','PAPERLESS_CDMS','DOCARE','MOBILE_NURSING')
    UNION
    SELECT DISTINCT to_system_code AS sysc, to_schema_name AS sch, to_table_name AS tab
    FROM asset.asset_relations WHERE to_system_code IN
        ('TRANSFUSION_NEW','ADVERSE_EVENT_NEW','PATHOLOGY','PAPERLESS_CDMS','DOCARE','MOBILE_NURSING')""")
existing_vd = q_ro("""
    SELECT DISTINCT system_code, schema_name, table_name, column_name
    FROM asset.asset_column_value_domains
    WHERE system_code IN ('TRANSFUSION_NEW','ADVERSE_EVENT_NEW','PATHOLOGY',
                          'PAPERLESS_CDMS','DOCARE','MOBILE_NURSING')""")
print(f"    tables={len(tables)} cols={len(cols)} rel_endpoints={len(rels)} existing_vd_cols={len(existing_vd)}")

rel_tables = {(r["sysc"], (r["sch"] or "").upper(), (r["tab"] or "").upper()) for r in rels}
vd_cols = {(v["system_code"], (v["schema_name"] or "").upper(), (v["table_name"] or "").upper(),
            (v["column_name"] or "").upper()) for v in existing_vd}
cols_by_tab: dict[tuple, list[dict]] = defaultdict(list)
for c in cols:
    cols_by_tab[(c["system_code"], c["schema_name"], c["table_name"])].append(dict(c))

print("[2/4] screening candidates ...")
summary_all = {}
for sysc in SYSTEMS:
    sys_tabs = [t for t in tables if t["system_code"] == sysc]
    bl_tabs = {u.upper() for u in BLACKLIST.get((sysc,), set())}
    bl_schemas = {s.upper() for s in BLACKLIST_SCHEMAS.get(sysc, set())}
    spec_excl = {u.upper() for u in SPECIAL_EXCLUDE.get(sysc, set())}
    focus = SPECIAL_FOCUS.get(sysc, set())
    cands = []
    excluded_stat: dict[str, int] = defaultdict(int)
    for t in sys_tabs:
        sch_u = (t["schema_name"] or "").upper()
        tab_u = (t["table_name"] or "").upper()
        key = (sch_u, tab_u)
        if (t["include_status"] or "").startswith("excluded"):
            excluded_stat["include_excluded"] += len(cols_by_tab.get((t["system_code"], t["schema_name"], t["table_name"]), []))
            continue
        if tab_u in bl_tabs and (not bl_schemas or sch_u in bl_schemas):
            excluded_stat["blacklist"] += 1
            continue
        if tab_u in spec_excl:
            excluded_stat["special_exclude"] += 1
            continue
        if TABLE_EXCLUDE.search(tab_u):
            excluded_stat["table_name_pattern"] += 1
            continue
        rows = parse_rows(t["row_count_stats"])
        if rows is not None and rows >= 5_000_000:
            excluded_stat["tier_c_rows"] += 1
            continue
        in_rel = (sysc, sch_u, tab_u) in rel_tables
        dict_tab = is_dict_table(tab_u)
        if not (dict_tab or in_rel or (rows is not None and 10 <= rows <= 2_000_000) or tab_u in focus):
            excluded_stat["not_in_priority_scope"] += 1
            continue
        tier = "A" if (rows is not None and rows < 200_000) else "B"
        prio = 0 if dict_tab else (1 if in_rel else 2)
        if tab_u in focus:
            prio = min(prio, 0)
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
            if cu in SENSITIVE_EQUAL or cu.split(".")[-1] in SENSITIVE_EQUAL:
                continue
            words = split_words(cname)
            if words & SENSITIVE_WORDS:
                continue
            cn = (c["column_name_cn"] or "") + (c.get("comment") or "")
            if any(w in (cn or "") for w in CN_SENSITIVE):
                continue
            if not (words & KEYWORDS):
                continue
            if (sysc, sch_u, tab_u, cu) in vd_cols:
                continue   # 已有值域行（confirmed/pending/conflicted）不重复采
            cands.append({
                "system_code": sysc, "source_code": c["source_code"],
                "schema_name": t["schema_name"], "table_name": t["table_name"],
                "column_name": cname, "data_type": dt, "length": c["length"],
                "row_count": rows, "tier": tier, "priority": prio,
                "is_dict_table": dict_tab, "in_relations": in_rel,
            })
    # 每表 ≤ 8 列防单表刷屏；再全局排序取 100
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
        if len(final) >= 100:
            break
    tier_dist = {"A": sum(1 for c in final if c["tier"] == "A"),
                 "B": sum(1 for c in final if c["tier"] == "B"),
                 "C_excluded_early": excluded_stat.get("tier_c_rows", 0)}
    doc = {
        "generated_at": NOW, "system_code": sysc, "candidate_total": len(final),
        "tier_distribution": tier_dist,
        "excluded_stat": dict(excluded_stat),
        "special_notes": {
            "exclude_tables": sorted(spec_excl),
            "focus_tables": sorted(focus),
            "blacklist_tables": sorted(bl_tabs),
        },
        "candidates": final,
    }
    (OUT / f"candidates_{sysc}.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    summary_all[sysc] = {"total": len(final), "tier": tier_dist}
    print(f"[sys] {sysc}: candidates={len(final)} tier={tier_dist} excluded={dict(excluded_stat)}")

summary_all["_meta"] = {"generated_at": NOW, "note": "T3-S3.1 静态筛选；活采需用户点名批准且限 22:00–06:00"}
(OUT / "candidates_summary.json").write_text(json.dumps(summary_all, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
print("[out] candidates_summary.json")
print("[DONE] T3-S3.1 screening complete")

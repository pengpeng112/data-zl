# -*- coding: utf-8 -*-
"""222 T5-S5.1/S5.2/S5.3 关系补全（本地离线；输入全部为已拷回产物与 r205 本地文件，零连库）。

S5.1 声明外键清洗 → relation_scope='r222_t5_declared_fk'（父列确定 confidence='A'，推断 'C'）
S5.2 十系统结构候选 → relation_scope='r222_t5_struct_cand'（confidence='C'，每系统 ≤20）
S5.3 草稿统一体检：903 既有草稿 + S5.1/S5.2 新条目按 S1.5 规则再分桶（含自连接排除）
    → all_drafts_dedup_audit.csv + 一页纸关系复核总包.md（A 建议批准 / B 需过目 / C 建议驳回）

输入：
  output_r205/r205-20260926/analysis/r6_fk_relation_candidates_208B.csv   701 条 FK 候选
  output_r222/t2_metadata_sync/out/t2_schema_name_map.csv                 schema 平台写法映射
  output_r222/t1_platform_audit/out/platform_keys.json                    表/列键集合
  output_r222/t1_platform_audit/out/platform_pk_types.json                pk + 列类型（四键）
  output_r222/t1_platform_audit/out/raw_formal_relations.json             1,413 正式关系
  output_r222/t1_platform_audit/out/raw_relation_reviews.json             948 审核记录

输出：output_r222/t5_relations/
不连任何库；不涉凭据；无患者明细。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "t5_relations"
NOW = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

R6 = Path("开发起步包/output_r205/r205-20260926/analysis/r6_fk_relation_candidates_208B.csv")
S1_OUT = HERE.parent / "t1_platform_audit" / "out"
T2_OUT = HERE.parent / "t2_metadata_sync" / "out"
T1_BUCKET_CSV = HERE.parent / "t1_human_decisions" / "关系草稿分桶_B.csv"

_ap = argparse.ArgumentParser(description="222/223 声明外键清洗 + 十系统结构候选 + 草稿统一体检")
_ap.add_argument("--r6-csv", default=str(R6))
_ap.add_argument("--s1-out", default=str(S1_OUT))
_ap.add_argument("--t2-out", default=str(T2_OUT))
_ap.add_argument("--t1-bucket-csv", default=str(T1_BUCKET_CSV))
_ap.add_argument("--out-dir", default=str(OUT))
_args, _ = _ap.parse_known_args()
R6 = Path(_args.r6_csv)
S1_OUT = Path(_args.s1_out)
T2_OUT = Path(_args.t2_out)
T1_BUCKET_CSV = Path(_args.t1_bucket_csv)
OUT = Path(_args.out_dir)
OUT.mkdir(parents=True, exist_ok=True)

SAMPLE_SCHEMAS = {"SCOTT", "HR", "IX", "OE", "PM", "SH", "BI"}
PLACEHOLDER_PAT = re.compile(r"待补查|all_cons_columns")
WEAK_KEYS = {"ID", "STATUS", "FLAG", "TYPE", "CREATE_BY", "UPDATE_BY", "REMARK", "SORT", "SEQ"}
GUARDED_KEYS = {"PATIENT_ID": "PATIENT", "VISIT_ID": "VISIT", "DEPT_CODE": "DEPT"}
FANCYHIS_A = {1030, 995, 853, 1032, 854, 889, 896, 888, 899, 855, 857, 860, 877,
              892, 898, 998, 1029, 851, 871, 997, 1010, 1011, 1019, 1037, 1038}
APPROVED_NO_PROMOTE = {711, 721, 729, 817, 766}
CHAR_T = re.compile(r"CHAR|TEXT|STRING", re.I)


def split_cols(s: str) -> list[str]:
    if not s:
        return []
    return [c.strip().upper() for c in re.split(r"[+,]", s.strip()) if c.strip()]


def type_class(dt: str) -> str:
    return "char" if CHAR_T.search(dt or "") else "num"


# ---------------------------------------------------------------- 平台数据
keys = json.load(open(S1_OUT / "platform_keys.json", encoding="utf-8"))
pkt = json.load(open(S1_OUT / "platform_pk_types.json", encoding="utf-8"))
formals = json.load(open(S1_OUT / "raw_formal_relations.json", encoding="utf-8"))["relations"]
reviews = json.load(open(S1_OUT / "raw_relation_reviews.json", encoding="utf-8"))["reviews"]

src2system: dict[str, str] = {}
for k in pkt:
    sysc, srcc = k.split("|", 2)[:2]
    src2system[srcc] = sysc
# 四键 → 表元组
tab4: dict[tuple[str, str, str, str], dict] = {}
for k, v in pkt.items():
    sysc, srcc, sch, tab = k.split("|", 3)
    tab4[(sysc, srcc, sch, tab)] = v
# 列存在性（跨系统合并口径，与 T1 一致）
cols_by_st = {k: set(v) for k, v in keys["columns_by_st"].items()}

smap: dict[tuple[str, str], str] = {}
for r in csv.DictReader(open(T2_OUT / "t2_schema_name_map.csv", encoding="utf-8-sig")):
    if r.get("action") == "map":
        smap[(r["source_code"], (r["r205_schema"] or "").upper())] = r["platform_schema"]


def resolve_tab(source: str, schema: str | None, table: str) -> tuple[str, str, str] | None:
    """(source, r205_schema, r205_table) → (system, P_SCH, P_TAB) 或 None。"""
    sysc = src2system.get(source)
    if not sysc or not table:
        return None
    sch_u = (schema or "").upper()
    mapped = smap.get((source, sch_u), sch_u)
    if (sysc, source, mapped, table.upper()) in tab4:
        return sysc, mapped, table.upper()
    return None


# ================================================================ S5.1 声明外键清洗
print("[S5.1] cleaning declared FK candidates ...")
r6 = list(csv.DictReader(open(R6, encoding="utf-8-sig")))
stat = Counter()
kept, unresolved, dropped = [], [], []
seen_keys: set[tuple] = set()

# T2 导入预览中的表（新表或补列对象）→ dropped 可恢复判定（child/parent 任一命中即可恢复）
try:
    _t2ins = list(csv.DictReader(open(T2_OUT / "t2_insert_preview.csv", encoding="utf-8-sig")))
    t2_tabs = {(r["schema_name"].upper(), r["table_name"].upper()) for r in _t2ins}
except Exception:
    t2_tabs = set()


def _recoverable(source: str, c_sch: str, c_tab: str, p_sch: str, p_tab: str) -> bool:
    def in_t2(sch, tab):
        mapped = smap.get((source, (sch or "").upper()), (sch or "").upper())
        return (mapped, (tab or "").upper()) in t2_tabs
    return in_t2(c_sch, c_tab) or in_t2(p_sch, p_tab)

for r in r6:
    src = r["source"]
    base = {"source": src, "fk_name": r["fk_name"], "definition": (r["definition"] or "")[:160]}
    if src.startswith("hisbase"):
        dropped.append({**base, "reason": "hisbase 源（与 his_source 同 RAC）"})
        stat["drop_hisbase"] += 1
        continue
    if (r["disabled"] or "").strip().lower() == "true":
        dropped.append({**base, "reason": "disabled=True"})
        stat["drop_disabled"] += 1
        continue
    child_cols = split_cols(r["child_cols"])
    parent_cols_raw = (r["parent_cols"] or "").strip()
    parent_cols_declared = [] if (not parent_cols_raw or PLACEHOLDER_PAT.search(parent_cols_raw)) \
        else split_cols(parent_cols_raw)
    if not child_cols:   # 血透 31 条：child_cols 空按计划点名剔除
        dropped.append({**base, "reason": "child_cols 空（222 §6-S5.1-1 点名剔除；definition 可解析但不采信）"})
        stat["drop_child_empty"] += 1
        continue
    stat["child_cols_ok"] += 1

    def split_qualified(q: str) -> tuple[str | None, str]:
        parts = [p for p in (q or "").split(".") if p.strip()]
        if len(parts) >= 2:
            return ".".join(parts[:-1]), parts[-1]
        return None, parts[-1] if parts else ""

    c_sch, c_tab = split_qualified(r["child_table"])
    p_sch, p_tab = split_qualified(r["parent_table"])
    if not p_sch:
        p_sch = c_sch
    # 示例 schema
    for s in (c_sch, p_sch):
        if s and s.upper() in SAMPLE_SCHEMAS:
            dropped.append({**base, "reason": f"示例 schema {s}"})
            stat["drop_sample_schema"] += 1
            break
    else:
        ct = resolve_tab(src, c_sch, c_tab)
        pt = resolve_tab(src, p_sch, p_tab)
        if ct is None or pt is None:
            dropped.append({**base, "reason": f"表不在平台 child={'Y' if ct else 'N'} parent={'Y' if pt else 'N'}"
                                         f" (c={c_sch}.{c_tab}, p={p_sch}.{p_tab})"})
            stat["drop_table_missing"] += 1
            continue
        # 列存在性
        c_key = (ct[0], src, ct[1], ct[2])
        p_key = (pt[0], src, pt[1], pt[2])
        c_cols_meta = {k.upper(): v for k, v in (tab4.get(c_key, {}).get("cols") or {}).items()}
        p_cols_meta = {k.upper(): v for k, v in (tab4.get(p_key, {}).get("cols") or {}).items()}
        missing = [c for c in child_cols if c not in c_cols_meta]
        missing += [c for c in (parent_cols_declared or []) if c not in p_cols_meta]
        if missing:
            rec = _recoverable(src, c_sch, c_tab, p_sch, p_tab)
            dropped.append({**base, "reason": f"列不在平台: {','.join(missing[:4])}",
                            "recoverable_after_t2": rec})
            stat["drop_column_missing"] += 1
            if rec:
                stat["drop_column_recoverable"] += 1
            continue
        # 父列补名（parent_cols 为占位时）
        inferred = False
        if not parent_cols_declared:
            p_pk_cols = set(split_cols(tab4.get(p_key, {}).get("pk", "")))
            resolved = []
            ok = True
            for cc in child_cols:
                if cc in p_cols_meta and (cc in p_pk_cols):
                    resolved.append(cc)
                else:
                    ok = False
                    break
            if ok:
                parent_cols_declared = resolved
                inferred = True
                stat["parent_col_inferred"] += 1
            else:
                unresolved.append({**base, "child": f"{ct[1]}.{ct[2]}", "parent": f"{pt[1]}.{pt[2]}",
                                   "child_cols": ",".join(child_cols),
                                   "reason": "父列缺失且不满足同名+pk/唯一推断（留 S5.1b 字典补查）"})
                stat["parent_unresolved"] += 1
                continue
        if len(parent_cols_declared) != len(child_cols):
            unresolved.append({**base, "child": f"{ct[1]}.{ct[2]}", "parent": f"{pt[1]}.{pt[2]}",
                               "child_cols": ",".join(child_cols),
                               "reason": f"两侧列数不等 {len(child_cols)} vs {len(parent_cols_declared)}"})
            stat["col_mismatch"] += 1
            continue
        norm = (f"{ct[1]}.{ct[2]}", tuple(sorted(child_cols)), f"{pt[1]}.{pt[2]}",
                tuple(sorted(parent_cols_declared)))
        if norm in seen_keys:
            stat["dup_in_batch"] += 1
            continue
        seen_keys.add(norm)
        kept.append({
            "source": src, "system_code": ct[0], "source_code": src,
            "from_schema_name": ct[1], "from_table_name": ct[2],
            "from_columns": "+".join(sorted(child_cols)),
            "to_schema_name": pt[1], "to_table_name": pt[2],
            "to_columns": "+".join(sorted(parent_cols_declared)),
            "relation_scope": "r222_t5_declared_fk",
            "confidence": "C" if inferred else "A",
            "note": "父列按同名推断" if inferred else "源端声明 FK（definition/parent_cols 原生）",
            "validation_status": "declared_fk",
        })
        stat["kept"] += 1

w5 = lambda name, header, rows: (  # noqa: E731
    (OUT / name).write_text(
        "\ufeff" + "\n".join([",".join(header)] + [",".join(str(r.get(h, "")) for h in header) for r in rows]) + "\n",
        encoding="utf-8"), print(f"[out] {name} rows={len(rows)}"))

hdr = ["source", "system_code", "source_code", "from_schema_name", "from_table_name", "from_columns",
       "to_schema_name", "to_table_name", "to_columns", "relation_scope", "confidence", "note",
       "validation_status"]
w5("t5_declared_fk_candidates.csv", hdr, kept)
w5("fk_parent_cols_unresolved.csv",
   ["source", "fk_name", "child", "parent", "child_cols", "reason", "definition"], unresolved)
w5("fk_dropped.csv", ["source", "fk_name", "reason", "recoverable_after_t2", "definition"], dropped)

# 可恢复预估汇总（打标在主循环；仅统计，不改变本轮结论）
recov = sum(1 for r in dropped if r.get("recoverable_after_t2"))
print(f"[S5.1] 可恢复预估：dropped 中仍有 {recov} 条受 T2 表涉及（kept={stat['kept']} unresolved={stat['parent_unresolved']}）")
print(f"[S5.1] kept={stat['kept']} unresolved={stat['parent_unresolved']} dropped={len(dropped)} "
      f"(sample={stat['drop_sample_schema']}, hisbase={stat['drop_hisbase']}, disabled={stat['drop_disabled']}, "
      f"child_empty={stat['drop_child_empty']}, table_missing={stat['drop_table_missing']}, "
      f"col_missing={stat['drop_column_missing']}, col_mismatch={stat['col_mismatch']}, dup={stat['dup_in_batch']})")

# ================================================================ S5.2 十系统结构候选
print("[S5.2] structural candidates for 10 zero-relation systems ...")
ZERO_REL_SYSTEMS = ["EMERGENCY_CLINIC", "SDDW_PROD", "ADVERSE_EVENT", "PATHOLOGY", "PHYSICAL_EXAM",
                    "OCCUPATIONAL_DISEASE", "RESEARCH_MYSQL", "QUEUE", "HEARING_TEST", "ECG"]
struct_all = []
for sysc in ZERO_REL_SYSTEMS:
    sys_tabs = {k: v for k, v in tab4.items() if k[0] == sysc}
    # 表清单与列→候选父表索引
    col_index: dict[tuple[str, str], list] = defaultdict(list)   # (SCH,TAB) -> meta
    pk_index: dict[tuple[str, str, str], list] = defaultdict(list)   # (SCH,COL) -> tabs
    all_tabs_meta: list[dict] = []
    for k, v in sys_tabs.items():
        sch, tab = k[2], k[3]
        meta = {"schema": sch, "table": tab, "pk": set(split_cols(v.get("pk", ""))), "cols": v.get("cols", {})}
        col_index[(sch, tab)].append(meta)
        all_tabs_meta.append(meta)
        for c in meta["pk"]:
            pk_index[(sch, c)].append(meta)
    cands: list[dict] = []
    for k, v in sys_tabs.items():
        child_sch, child_tab = k[2], k[3]
        child_meta = col_index[(child_sch, child_tab)]
        if not child_meta:
            continue
        cmeta = child_meta[0]
        for col, dt in sorted(cmeta["cols"].items()):
            if col in WEAK_KEYS:
                continue
            guarded_ok = True
            is_guarded = col in GUARDED_KEYS
            if is_guarded:
                guard_word = GUARDED_KEYS[col]
                pk_parents = [m for m in pk_index.get((child_sch, col), []) if m["table"] != child_tab]
                pk_parents = [m for m in pk_parents if guard_word in m["table"].upper()]
                if not pk_parents:
                    continue
            sem_parents = []
            if col.endswith("_ID") and len(col) > 4:
                stem = col[:-3]
                # 语义对应 = 父表名【包含】词干（表 APPLY 的 APPLY_ID、表 adverse_doc 的 DOC_ID）
                sem_parents = [m for m in all_tabs_meta
                               if m["table"] != child_tab and stem in m["table"].upper()]
            parents = (pk_parents if is_guarded else
                       [m for m in pk_index.get((child_sch, col), []) if m["table"] != child_tab]) or sem_parents
            if not parents:
                continue
            for pmeta in parents[:1]:
                pdt = pmeta["cols"].get(col)
                if not pdt or type_class(pdt) != type_class(dt):
                    continue
                via_pk = col in pmeta["pk"]
                cands.append({
                    "system_code": sysc,
                    "from_schema_name": child_sch, "from_table_name": child_tab, "from_columns": col,
                    "to_schema_name": pmeta["schema"], "to_table_name": pmeta["table"],
                    "to_columns": col,
                    "relation_scope": "r222_t5_struct_cand",
                    "confidence": "C",
                    "note": ("父表主键同名（主表判定）" if via_pk else "父表名与列名词干语义对应"),
                    "validation_status": "structural_candidate",
                })
    # 去重 + 每表 ≤4 + 每系统 ≤20
    seen2 = set()
    per_tab: dict[tuple, int] = defaultdict(int)
    uniq = []
    for c in cands:
        nk = (c["from_schema_name"], c["from_table_name"], c["from_columns"],
              c["to_schema_name"], c["to_table_name"], c["to_columns"])
        if nk in seen2 or c["from_table_name"] == c["to_table_name"]:
            continue
        seen2.add(nk)
        tk = (c["from_schema_name"], c["from_table_name"])
        if per_tab[tk] >= 4:
            continue
        per_tab[tk] += 1
        uniq.append(c)
        if len(uniq) >= 20:
            break
    struct_all.extend(uniq)
    print(f"[sys] {sysc}: struct_cand={len(uniq)}")
w5("t5_struct_candidates.csv",
   ["system_code", "from_schema_name", "from_table_name", "from_columns",
    "to_schema_name", "to_table_name", "to_columns", "relation_scope", "confidence", "note",
    "validation_status"], struct_all)
print(f"[S5.2] struct_cand_total={len(struct_all)}")

# ================================================================ S5.3 草稿统一体检
print("[S5.3] unified draft audit ...")
# 既有草稿的 T1 分桶结论（t1_human_decisions/关系草稿分桶_B.csv）
t1_bucket_by_id: dict[int, str] = {}
t1_bucket_csv = T1_BUCKET_CSV
for r in csv.DictReader(open(t1_bucket_csv, encoding="utf-8-sig")):
    t1_bucket_by_id[int(r["review_id"])] = r["bucket"]


def norm_endpoint(raw_table, schema_hint=None):
    parts = [p for p in (raw_table or "").split(".") if p.strip()]
    if len(parts) >= 2:
        return ".".join(parts[:-1]).upper(), parts[-1].upper()
    return (schema_hint or "").upper(), (raw_table or "").upper()


def s15_key(f_sch, f_tab, f_cols, t_sch, t_tab, t_cols):
    return (f"{f_sch}.{f_tab}".upper(), tuple(sorted(f_cols)), f"{t_sch}.{t_tab}".upper(),
            tuple(sorted(t_cols)))


formal_keys = set()
for fr in formals:
    fs = (fr.get("from_schema_name") or "").upper() or (fr.get("from_table") or "").split(".")[0].upper()
    ts = (fr.get("to_schema_name") or "").upper() or (fr.get("to_table") or "").split(".")[0].upper()
    ft = (fr.get("from_table_name") or fr.get("from_table") or "").split(".")[-1].upper()
    tt = (fr.get("to_table_name") or fr.get("to_table") or "").split(".")[-1].upper()
    formal_keys.add(s15_key(fs, ft, split_cols(fr.get("from_columns")), ts, tt, split_cols(fr.get("to_columns"))))

draft_keys = set()
for rv in reviews:
    fs, ft = norm_endpoint(rv.get("from_table"))
    ts, tt = norm_endpoint(rv.get("to_table"))
    draft_keys.add(s15_key(fs, ft, split_cols(rv.get("from_columns")), ts, tt, split_cols(rv.get("to_columns"))))

audit_rows = []


def audit_row(origin, oid, status, bucket, r, note=""):
    fs = (r.get("from_schema_name") or norm_endpoint(r.get("from_table"))[0]).upper()
    ft = (r.get("from_table_name") or norm_endpoint(r.get("from_table"))[1]).upper()
    ts = (r.get("to_schema_name") or norm_endpoint(r.get("to_table"))[0]).upper()
    tt = (r.get("to_table_name") or norm_endpoint(r.get("to_table"))[1]).upper()
    fc = split_cols(r.get("from_columns"))
    tc = split_cols(r.get("to_columns"))
    self_join = (f"{fs}.{ft}" == f"{ts}.{tt}")
    dup_formal = s15_key(fs, ft, fc, ts, tt, tc) in formal_keys
    b = bucket
    if self_join:
        b, note = "C_SELF_JOIN", note or "自连接（219 §9 1033 案例：先人工确认别名语义）"
    elif dup_formal:
        b, note = "C_DUP_FORMAL", note or "与正式关系归一化键重复"
    audit_rows.append({
        "origin": origin, "origin_id": oid, "review_status": status, "bucket": b,
        "from": f"{fs}.{ft}", "to": f"{ts}.{tt}",
        "from_columns": "+".join(sorted(fc)), "to_columns": "+".join(sorted(tc)),
        "confidence": r.get("confidence") or "", "note": note,
    })


# 既有草稿（T1 桶结论直接复用）
for r in reviews:
    if r["review_status"] != "draft":
        continue
    b = t1_bucket_by_id.get(r["id"], "")
    audit_rows.append({"origin": "T1_draft", "origin_id": r["id"], "review_status": "draft",
                       "bucket": ("T1_" + b) if b else "T1_UNBUCKETED",
                       "from": r.get("from_table"), "to": r.get("to_table"),
                       "from_columns": r.get("from_columns") or "", "to_columns": r.get("to_columns") or "",
                       "confidence": r.get("confidence") or "", "note": (r.get("source_evidence") or "")[:60]})
# S5.1 新条目（对 kept 再过查重/自连接）
for r in kept:
    audit_row("T5_declared_fk", f"{r['source_code']}.{r['from_table_name']}.{r['from_columns']}",
              "new_candidate", "A_DECLARED" if r["confidence"] == "A" else "B_INFERRED", r,
              r.get("note", ""))
# S5.2 新条目
for i, r in enumerate(struct_all, start=1):
    audit_row("T5_struct_cand", f"{r['system_code']}#{i}", "new_candidate", "B_STRUCT", r, r.get("note", ""))

wcsv_hdr = ["origin", "origin_id", "review_status", "bucket", "from", "to", "from_columns",
            "to_columns", "confidence", "note"]
buf = ["\ufeff" + ",".join(wcsv_hdr)]
for row in audit_rows:
    esc = lambda s: '"' + str(s or "").replace('"', '""') + '"'  # noqa: E731
    buf.append(",".join(esc(row[h]) for h in wcsv_hdr))
(OUT / "all_drafts_dedup_audit.csv").write_text("\n".join(buf) + "\n", encoding="utf-8-sig")
print(f"[out] all_drafts_dedup_audit.csv rows={len(audit_rows)}")

# 一页纸总包：A 建议批准 / B 需过目 / C 建议驳回
def rollup():
    a, b, c = [], [], []
    for row in audit_rows:
        bk = row["bucket"]
        if bk in ("A_DECLARED", "T1_A_RECOMMEND_APPROVE"):
            a.append(row)
        elif bk in ("B_INFERRED", "B_STRUCT", "T1_B_MANUAL_REVIEW"):
            b.append(row)
        elif bk.startswith("T1_C_") or bk == "C_SELF_JOIN":
            c.append(row)
        else:
            b.append(row)
    return a, b, c


a_bucket, b_bucket, c_bucket = rollup()
md = [
    "> 类别：证据（222-T5 关系复核总包）",
    "",
    f"# 一页纸关系复核总包（生成于 {NOW[:10]}，T5-S5.3 离线体检）",
    "",
    f"- 主体：既有草稿 903（T1 分桶结论复用）+ S5.1 声明外键有效条目 **{len(kept)}** + S5.2 结构候选 **{len(struct_all)}**",
    f"- **A 建议批准 {len(a_bucket)}** / **B 需过目 {len(b_bucket)}** / **C 建议驳回或先修元数据 {len(c_bucket)}**",
    f"- 214 E-A5 禁转项仍在：approved 711/721/729/817/766 不转 formal（除非你单独签批）",
    "",
    "## A 建议批准（勾选清单）",
    "| origin | id | from → to | 键列 | 备注 |",
    "|---|---|---|---|---|",
]
for r in a_bucket:
    md.append(f"| {r['origin']} | {r['origin_id']} | {r['from']} → {r['to']} | "
              f"{r['from_columns']} ↔ {r['to_columns']} | {r['note'][:50]} |")
md += ["", "## B 需过目（逐条人工）", "| origin | id | from → to | 键列 | 备注 |", "|---|---|---|---|---|"]
for r in b_bucket[:60]:
    md.append(f"| {r['origin']} | {r['origin_id']} | {r['from']} → {r['to']} | "
              f"{r['from_columns']} ↔ {r['to_columns']} | {r['note'][:50]} |")
if len(b_bucket) > 60:
    md.append(f"| …（其余 {len(b_bucket)-60} 条见 all_drafts_dedup_audit.csv 按 bucket 筛选） | | | | |")
md += ["", "## C 建议驳回或先修元数据", "| bucket | 数量 | 处置 |", "|---|---|---|"]
cc = Counter(r["bucket"] for r in c_bucket)
for bk, n in cc.most_common():
    disp = ("与正式关系重复/平台已有，无需再批" if bk == "C_DUP_FORMAL" else
            "端点/列元数据缺失，T2 回灌后重体检" if bk in ("C_MISSING_META", "T1_C_MISSING_META") else
            "自连接需人工确认别名语义" if bk == "C_SELF_JOIN" else
            "两侧列数不等，修数据后再审" if "MISMATCH" in bk else "重复/无效草稿，建议驳回")
    md.append(f"| {bk} | {n} | {disp} |")
(OUT / "一页纸关系复核总包.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print(f"[out] 一页纸关系复核总包.md A={len(a_bucket)} B={len(b_bucket)} C={len(c_bucket)}")

summary = {
    "generated_at": NOW,
    "s5_1": {"kept": len(kept), "unresolved": len(unresolved), "dropped": len(dropped),
             "confidence_a": sum(1 for k in kept if k["confidence"] == "A"),
             "confidence_c": sum(1 for k in kept if k["confidence"] == "C"),
             "recoverable_after_t2": recov,
             "stat": dict(stat)},
    "s5_2": {"total": len(struct_all),
             "by_system": dict(Counter(c["system_code"] for c in struct_all))},
    "s5_3": {"audit_rows": len(audit_rows),
             "a_recommend": len(a_bucket), "b_manual": len(b_bucket), "c_reject": len(c_bucket)},
}
(OUT / "t5_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print("[DONE]", json.dumps(summary, ensure_ascii=False)[:400])

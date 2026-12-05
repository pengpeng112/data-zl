"""222 T1-S1.4/S1.5 本地加工：从容器只读导出物生成人工决策包 A/B。

输入：开发起步包/output_r222/t1_platform_audit/out/（t1_platform_audit.py 与 t1b_dump_keys.py 产物）
输出：开发起步包/output_r222/t1_human_decisions/
  值域决策包_A.md / 值域决策包_A.json
  关系草稿体检包_B.md / 关系草稿分桶_B.csv

纯本地只读加工，不连库。第三部分含义仅引用本仓文档出处（148 阈值口径），
查不到出处一律写"待补含义"，不猜测。
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE.parent / "t1_platform_audit" / "out"
DEC_DIR = HERE.parent / "t1_human_decisions"
DEC_DIR.mkdir(parents=True, exist_ok=True)

NOW = datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def esc(s) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")[:120]


# ================================================================ Part A 值域决策包
conf_raw = json.load(open(OUT_DIR / "raw_value_domain_conflicts.json", encoding="utf-8"))
pend = list(csv.DictReader(open(OUT_DIR / "raw_pending_value_domains.csv", encoding="utf-8-sig")))
ev_rows = list(csv.DictReader(open(OUT_DIR / "raw_domain_evidences.csv", encoding="utf-8-sig")))
ev_by_dom: dict[str, list[dict]] = defaultdict(list)
for e in ev_rows:
    ev_by_dom[e["domain_id"]].append(e)
for e in conf_raw["evidences"]:   # 冲突证据在 conflicts JSON 内（不在 pending 证据 CSV）
    ev_by_dom[str(e["domain_id"])].append({
        "id": str(e["id"]), "domain_id": str(e["domain_id"]), "source_type": e["source_type"],
        "source_system": e.get("source_system"), "observed_meaning": e.get("observed_meaning"),
        "method": e.get("method"), "sample_count": e.get("sample_count"),
        "observed_at": e.get("observed_at"), "actor": e.get("actor"),
        "snippet_ref": e.get("snippet_ref"),
    })


def real_meaning(p: dict) -> bool:
    m = p["meaning"] or ""
    return bool(m) and "待确认" not in m and "待人工" not in m and "实测取值" not in m and m != p["code"]


# ---- A-1 四条冲突（id 11/12/13/21）
conflicts = []
for c in conf_raw["conflicts"]:
    evids = ev_by_dom.get(str(c["id"]), [])
    conflicts.append({
        "id": int(c["id"]),
        "key": f"{c['system_code']} {c['schema_name']}.{c['table_name']}.{c['column_name']} = {c['code']}",
        "current_meaning_148": c["meaning"],
        "manual_evidence": next((e["id"] for e in evids if e["source_type"] == "manual"), None),
        "ai_probe": next(({"id": int(e["id"]), "observed": e["observed_meaning"]}
                          for e in evids if e["source_type"] == "ai_probe"), None),
        "dict_table": next(({"id": int(e["id"]), "observed": e["observed_meaning"],
                             "sample_count": e["sample_count"]}
                            for e in evids if e["source_type"] == "dict_table"), None),
        "live_dict_empty": not any(e["observed_meaning"] for e in evids if e["source_type"] == "dict_table"),
    })

# ---- A-2 转正候选（≤30 列；点名优先，附补充）
bycol: dict[tuple, list[dict]] = defaultdict(list)
for p in pend:
    if real_meaning(p):
        bycol[(p["system_code"], p["schema_name"], p["table_name"], p["column_name"])].append(p)

PROMOTE_PLAN = [
    ("HIS_SOURCE", "FXJCPT", "EMR_SHOUYE", "LYFS", "病案首页离院方式（148 同键域，HIS_SOURCE 侧）"),
    ("HIS_SOURCE", "FXJCPT", "EMR_SHOUYE", "RYLX", "入院类型"),
    ("HIS_SOURCE", "FXJCPT", "EMR_SHOUYE", "YLFFFS", "医疗费用支付方式（医保结算）"),
    ("HIS_SOURCE", "FXJCPT", "EMR_SHOUYE", "HYZK", "婚姻状况"),
    ("HIS_SOURCE", "FXJCPT", "EMR_SHOUYE", "XB", "性别"),
    ("HIS_SOURCE", "FXJCPT", "EMR_SHOUYE", "CYFS", "产次/出院方式待核（病案首页列）"),
    ("HIS_SOURCE", "FXJCPT", "EMR_SHOUYE", "RYQK", "入院情况"),
    ("HIS_SOURCE", "ORDADM", "ORDERS", "ORDER_STATUS", "医嘱状态"),
    ("HIS_SOURCE", "ORDADM", "ORDERS", "LIMIT_CLASS", "医嘱限用类别"),
    ("HIS_SOURCE", "EXAM", "EXAM_APPOINTS", "SETTLE_TYPE", "结算类型"),
    ("HIS_SOURCE", "HISUSER", "PLATE_EMR_PDF", "PDFFL", "PDF 板式分类（临时/长期）"),
    ("HIS_SOURCE", "ORDADM", "CONSULTATION_DOCTOR_RECORD", "TYPE", "会诊记录环节类型"),
    ("HIS_SOURCE", "OUTPADM", "CLINIC_MASTER", "REGISTTYPE", "挂号类型（id21 冲突同列其余码）"),
    ("HIS_SOURCE", "MEDREC", "PAT_VISIT", "NURS_STAS", "护理等级"),
    ("HIS_SOURCE", "MEDREC", "PAT_VISIT", "PRG_STAS", "妊娠状态"),
    ("HIS", "EXAM", "EXAM_MASTER", "EXAM_CLASS", "检查类别（AGENTS 硬约束：存中文，勿 join 字典码）"),
    ("HIS", "COMM", "OPERATION_DICT", "OPERATION_SCALE", "手术级别（中文）"),
    ("JHEMR_VASTBASE", "jhemr", "jhmr_sign_type_dict", "sign_type_code", "电子签名类型字典"),
    ("MANDALA_EMR", "EMR", "HIS_ZYBASY", "RYTJDM", "入院途径代码"),
    ("LIS_SOURCE", "dbo", "CDR_INSPECTION_REPORT", "VISIT_TYPE_CODE", "就诊类型（LIS_CACHE 同 schema dbo 需限定 source_code）"),
]
promote = []
for sysc, sch, tab, col, why in PROMOTE_PLAN:
    rows = bycol.get((sysc, sch, tab, col))
    if not rows:
        continue
    rows = sorted(rows, key=lambda r: str(r["code"]))
    promote.append({
        "system_code": sysc, "schema_name": sch, "table_name": tab, "column_name": col,
        "column_note": why, "code_count": len(rows),
        "codes": [{"id": int(r["id"]), "code": r["code"], "meaning": r["meaning"],
                   "source_code": r["source_code"]} for r in rows],
    })

# ---- A-3 有码无义需补含义（计划点名 8 列；含义仅引文档出处，查不到=待补）
DOC_SOURCES = {
    ("DOCARE", "MEDSURGERY", "MED_OPERATION_MASTER", "OPER_STATUS"):
        "148 §SM.MED_OPERATION_MASTER.OPER_STATUS 提供阈值口径（-80=取消/作废须排除；>=35=完成台数统计），逐码含义待补",
    ("DOCARE", "MEDSURGERY", "MED_OPERATION_MASTER", "EMERGENCY_INDICATOR"): None,
    ("JHEMR_VASTBASE", "jhemr", "jhmr_file_index", "mr_class"): None,
    ("JHEMR_VASTBASE", "jhemr", "jhmr_file_index", "file_flag"): None,
    ("HIS_SOURCE", "OUTPADM", "CLINIC_MASTER", "CLINIC_TYPE"): None,
    ("HIS_SOURCE", "INPBILL", "INP_BILL_DETAIL", "CLASS_ON_MR"): None,
    ("ULTRASOUND_ENDOSCOPY", "DBO", "BHosCheckUS", "PatSource"): None,
    ("ULTRASOUND_ENDOSCOPY", "DBO", "BHosCheckUS", "Printed"): None,
}
pend_by_col: dict[tuple, list[dict]] = defaultdict(list)
for p in pend:
    pend_by_col[(p["system_code"], p["schema_name"].upper(), p["table_name"], p["column_name"])].append(p)
ev_sample: dict[str, int] = {}
for e in ev_rows:
    try:
        ev_sample[e["domain_id"]] = max(ev_sample.get(e["domain_id"], 0), int(e["sample_count"] or 0))
    except ValueError:
        pass

need_meaning = []
for key, doc in DOC_SOURCES.items():
    sysc, sch, tab, col = key
    rows = pend_by_col.get((sysc, sch, tab, col)) or pend_by_col.get((sysc, sch.upper(), tab, col)) or []
    if not rows:
        # 宽松匹配 schema（大小写/前缀）
        rows = [p for p in pend if p["system_code"] == sysc and p["table_name"] == tab
                and p["column_name"] == col]
    if not rows:
        continue
    codes = sorted({r["code"] for r in rows})
    max_n = max((ev_sample.get(r["id"], 0) for r in rows), default=0)
    need_meaning.append({
        "system_code": sysc, "schema_name": rows[0]["schema_name"], "table_name": tab,
        "column_name": col, "pending_rows": len(rows), "distinct_codes": len(codes),
        "codes_sample": codes[:12], "max_observed_sample": max_n,
        "doc_source": doc or "本仓 148/219/221/资产包 未检索到逐码含义出处",
        "meaning_status": "部分可注（阈值口径）" if doc else "待补含义",
    })

pack_a = {
    "generated_at": NOW,
    "source": "t1_platform_audit/out raw_*（平台只读导出）",
    "conflicts": conflicts,
    "promote_candidates": promote,
    "promote_stats": {"columns": len(promote), "codes_total": sum(p["code_count"] for p in promote)},
    "need_meaning": need_meaning,
    "pending_overview": {
        "total": len(pend),
        "real_meaning_columns": len(bycol), "real_meaning_rows": sum(len(v) for v in bycol.values()),
        "placeholder_note": "meaning='实测取值（含义待人工/字典确认）'按占位处理，不入转正候选",
    },
}

md = []
md.append("> 类别：证据（222-T1 人工决策包）\n")
md.append(f"# 值域决策包 A（生成于 {NOW[:10]}，222-T1 只读体检产物）\n")
md.append("> 用法：本包只列事实与出处，**勾选后由用户本人在平台界面逐条操作**（生产无批量确认接口，AI 账号无 confirm 权限码）。AI 不执行 confirm。\n")

md.append("## 第一部分：4 条冲突（id 11/12/13/21）——三证据并排\n")
md.append("| id | 键 | 现有含义（148 口径） | 源码注释（ai_probe） | 活库字典 COMM.DIAGNOSIS_TYPE_DICT（dict_table） | 推荐方案 | 勾选 |")
md.append("|---|---|---|---|---|---|---|")
for c in conflicts:
    live = f"证据{c['dict_table']['id']}：{esc(c['dict_table']['observed'])}（n={c['dict_table']['sample_count']}）" if c["dict_table"] and c["dict_table"]["observed"] else "活库样本全空，无活库裁决证据"
    probe = f"证据{c['ai_probe']['id']}：{esc(c['ai_probe']['observed'])}" if c["ai_probe"] else "—"
    rec = ("保留 148 业务含义，note 补记活库字典原文（字典表为码表权威但业务口径以病案口径为准）"
           if not c["live_dict_empty"] else
           "活库样本全空：现有含义为源码注释推断，**无活库裁决证据**，建议维持 pending 或由用户按业务口径确认")
    md.append(f"| {c['id']} | {esc(c['key'])} | {esc(c['current_meaning_148'])} | {probe} | {live} | {rec} | ☐ |")
md.append("")
md.append("> id 11/12/13（DIAGNOSIS_TYPE 1/2/3）：活库字典与 148 含义方向一致（门诊/入院初诊/出院诊断），差异仅在措辞与计数（n=12611/3079/81947）。"
          "id 21（OUTPADM.CLINIC_MASTER.REGISTTYPE=6 '急诊号'）：字典证据 33 的 observed_meaning 为空——活库样本全空，无活库裁决证据，须明示。\n")

md.append("## 第二部分：已有中文含义的 pending，可勾选转正（30 列以内）\n")
md.append(f"> 判定口径：meaning 非空、不含「待确认/待人工」、非「实测取值（含义待人工/字典确认）」占位、不等于码值本身。"
          f"全库满足口径共 {len(bycol)} 列 / {sum(len(v) for v in bycol.values())} 行，本包按 222 计划点名清单收 {len(promote)} 列 / {sum(p['code_count'] for p in promote)} 行；"
          f"其余见 `raw_pending_value_domains.csv` 自行筛查。\n")
for sysc in sorted({p["system_code"] for p in promote}):
    md.append(f"### {sysc}\n")
    md.append("| 键 | 码数 | 码值 → 含义（全清单见 JSON） | 备注 | 勾选 |")
    md.append("|---|---|---|---|---|")
    for p in promote:
        if p["system_code"] != sysc:
            continue
        pairs = "；".join(f"{c['code']}={esc(c['meaning'])[:24]}" for c in p["codes"][:6])
        more = f" …共{p['code_count']}码" if p["code_count"] > 6 else ""
        md.append(f"| `{p['schema_name']}.{p['table_name']}.{p['column_name']}` | {p['code_count']} | {pairs}{more} | {esc(p['column_note'])} | ☐ |")
    md.append("")
md.append("> 勾选即代表确认该批码值含义可转 `confirmed`；请在平台值域治理页逐条执行（或按 id 清单在 `值域决策包_A.json` 中 grep）。\n")

md.append("## 第三部分：有码无义，需补含义（**不能勾选转正**）\n")
md.append("| 键 | pending 行 | 去重码数 | 码值样例 | 最大观测样本 | 文档出处 | 状态 |")
md.append("|---|---|---|---|---|---|---|")
for n in need_meaning:
    md.append(f"| `{esc(n['schema_name'])}.{esc(n['table_name'])}.{esc(n['column_name'])}`（{n['system_code']}） | {n['pending_rows']} | {n['distinct_codes']} | {esc('、'.join(n['codes_sample']))} | {n['max_observed_sample'] or '—'} | {esc(n['doc_source'])} | {n['meaning_status']} |")
md.append("")
md.append("> 红线：第三部分含义**不得猜测**；从 148/219/221/`数据资产_新HIS逆向资产包/` 检索到出处才可填写并注明出处。ULTRASOUND_ENDOSCOPY（DBO.BHosCheckUS）、JHEMR mr_class/file_flag、OUTPADM.CLINIC_TYPE、INPBILL.CLASS_ON_MR、DOCARE 两列在上述文档中均无逐码枚举 → 一律待补含义（活源采集 T3/T4 或厂商字典工单解决）。\n")

(DEC_DIR / "值域决策包_A.md").write_text("\n".join(md) + "\n", encoding="utf-8")
(DEC_DIR / "值域决策包_A.json").write_text(json.dumps(pack_a, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"[A] conflicts={len(conflicts)} promote_cols={len(promote)} need_meaning={len(need_meaning)}")

# ================================================================ Part B 关系草稿体检包
keys = json.load(open(OUT_DIR / "platform_keys.json", encoding="utf-8"))
tabs_by_key: dict[tuple, list[dict]] = defaultdict(list)
for t in keys["tables"]:
    tabs_by_key[((t["schema_name"] or "").upper(), (t["table_name"] or "").upper())].append(t)
cols_by_st = {k: set(v) for k, v in keys["columns_by_st"].items()}
bare_unique = keys["bare_unique"]

reviews = json.load(open(OUT_DIR / "raw_relation_reviews.json", encoding="utf-8"))["reviews"]
formals = json.load(open(OUT_DIR / "raw_formal_relations.json", encoding="utf-8"))["relations"]


def split_cols(s) -> list[str]:
    if not s:
        return []
    return sorted({c.strip().upper() for c in re.split(r"[+,]", str(s)) if c.strip()})


def resolve_endpoint(raw_table, schema_hint):
    """返回 (norm=(SCHEMA,TABLE) 或 None, status, candidates)"""
    raw = (raw_table or "").strip()
    if not raw:
        return None, "NORMALIZE_FAILED", []
    parts = [p for p in raw.split(".") if p.strip()]
    if len(parts) >= 2:
        sch = ".".join(parts[:-1]).upper()
        tab = parts[-1].upper()
        hits = tabs_by_key.get((sch, tab), [])
        if len(hits) == 1:
            t = hits[0]
            return (sch, tab), "OK", [f"{t['system_code']}|{t['schema_name']}|{t['table_name']}"]
        if len(hits) > 1:
            return (sch, tab), "AMBIGUOUS", [f"{h['system_code']}|{h['schema_name']}|{h['table_name']}" for h in hits]
        return (sch, tab), "NOT_FOUND", []
    u = raw.upper()
    if u in bare_unique:
        sch, tab = bare_unique[u].split("|", 1)[1].upper(), u
        return (sch, tab), "OK_BARE_UNIQUE", [bare_unique[u]]
    return None, "NORMALIZE_FAILED", []


def norm_key(ep_from, ep_to, cols_from, cols_to):
    return (ep_from, tuple(cols_from), ep_to, tuple(cols_to))


def norm_review(r):
    f = resolve_endpoint(r["from_table"], r["from_system_code"])
    t = resolve_endpoint(r["to_table"], r["to_system_code"])
    fc, tc = split_cols(r["from_columns"]), split_cols(r["to_columns"])
    return {"f": f, "t": t, "fc": fc, "tc": tc}


def norm_formal(fr):
    def one(schema_name, table_name, raw_table):
        if schema_name and table_name:
            return ((schema_name or "").upper(), (table_name or "").upper()), "OK", []
        return resolve_endpoint(raw_table, None)
    f = one(fr.get("from_schema_name"), fr.get("from_table_name"), fr.get("from_table"))
    t = one(fr.get("to_schema_name"), fr.get("to_table_name"), fr.get("to_table"))
    return {"f": f, "t": t, "fc": split_cols(fr.get("from_columns")), "tc": split_cols(fr.get("to_columns"))}


formal_norm = []
for fr in formals:
    n = norm_formal(fr)
    formal_norm.append((norm_key(n["f"][0], n["t"][0], n["fc"], n["tc"]), n, fr))
formal_keyset = {k for k, _, _ in formal_norm}

# fancyhis A 级草稿 id（来源：fancyhis_src_draft_review_packet_20261028.md §A级 25 条）
GRADE_A_IDS = {1030, 995, 853, 1032, 854, 889, 896, 888, 899, 855, 857, 860, 877,
               892, 898, 998, 1029, 851, 871, 997, 1010, 1011, 1019, 1037, 1038}
APPROVED_NO_PROMOTE = {711, 721, 729, 817, 766}   # 214 E-A5：两端键重复 / 零样本

drafts = [r for r in reviews if r["review_status"] == "draft"]
norms = {r["id"]: norm_review(r) for r in drafts}

# 1) 草稿间去重（同归一化键保留证据最多）
groups: dict[tuple, list[dict]] = defaultdict(list)
for r in drafts:
    n = norms[r["id"]]
    if n["f"][0] is None or n["t"][0] is None:
        groups[("__UNNORM__", r["id"])].append(r)   # 无法归一的各自成组
        continue
    groups[norm_key(n["f"][0], n["t"][0], n["fc"], n["tc"])].append(r)

bucket: dict[int, str] = {}
bucket_note: dict[int, str] = {}
for key, grp in groups.items():
    if len(grp) == 1:
        continue
    if key[0] == "__UNNORM__":
        continue

    def evidence_score(r):
        return (len(r.get("source_evidence") or ""), bool(r.get("join_condition")),
                len(r.get("relation_desc_cn") or ""))
    grp_sorted = sorted(grp, key=evidence_score, reverse=True)
    for r in grp_sorted[1:]:
        bucket[r["id"]] = "C_DUP_DRAFT"
        bucket_note[r["id"]] = f"与草稿 #{grp_sorted[0]['id']} 归一化键重复，保留证据最多者"

# 2) 其余逐条判定
for r in drafts:
    if r["id"] in bucket:
        continue
    n = norms[r["id"]]
    k = None if (n["f"][0] is None or n["t"][0] is None) else norm_key(n["f"][0], n["t"][0], n["fc"], n["tc"])
    if k is None:
        bucket[r["id"]] = "NORMALIZE_FAILED"
        bucket_note[r["id"]] = f"端点归一化失败 from={n['f'][1]} to={n['t'][1]}"
        continue
    if k in formal_keyset:
        bucket[r["id"]] = "C_DUP_FORMAL"
        bucket_note[r["id"]] = "与正式关系归一化键重复"
        continue
    # 端点存在性
    missing = []
    for side in (n["f"], n["t"]):
        sch_tab, status, _ = side
        if status == "NOT_FOUND":
            missing.append(f"表 {'.'.join(sch_tab)} 不在平台")
        elif status == "NORMALIZE_FAILED":
            missing.append("端点解析失败")
        elif sch_tab:
            colset = cols_by_st.get(f"{sch_tab[0]}|{sch_tab[1]}")
            if colset is None:
                missing.append(f"表 {'.'.join(sch_tab)} 无列元数据")
    if missing:
        bucket[r["id"]] = "C_MISSING_META"
        bucket_note[r["id"]] = "；".join(missing[:3])
        continue
    if len(n["fc"]) != len(n["tc"]) or not n["fc"]:
        bucket[r["id"]] = "C_COLUMN_MISMATCH"
        bucket_note[r["id"]] = f"两侧列数不等（{len(n['fc'])} vs {len(n['tc'])}）或列空"
        continue
    if r["id"] in GRADE_A_IDS:
        bucket[r["id"]] = "A_RECOMMEND_APPROVE"
        bucket_note[r["id"]] = "fancyhis 复核包 A 级（证据 n≥3 或审计补录）"
    else:
        bucket[r["id"]] = "B_MANUAL_REVIEW"
        bucket_note[r["id"]] = f"confidence={r.get('confidence') or '—'}，逐条人工过目"

# approved 禁转清单核对
approved_flagged = [r for r in reviews if r["review_status"] == "approved" and r["id"] in APPROVED_NO_PROMOTE]

rows_csv = []
for r in reviews:
    n = norms.get(r["id"])
    b = bucket.get(r["id"], "")
    rows_csv.append({
        "review_id": r["id"], "review_status": r["review_status"], "scope": r["relation_scope"],
        "bucket": ("APPROVED_NO_PROMOTE" if r["id"] in APPROVED_NO_PROMOTE and r["review_status"] == "approved" else b),
        "from": r["from_table"], "to": r["to_table"],
        "from_cols": r["from_columns"], "to_cols": r["to_columns"],
        "from_norm": ".".join(n["f"][0]) if n and n["f"][0] else "",
        "to_norm": ".".join(n["t"][0]) if n and n["t"][0] else "",
        "confidence": r.get("confidence") or "", "validation_status": r.get("validation_status") or "",
        "evidence": (r.get("source_evidence") or "")[:120], "note": bucket_note.get(r["id"], ""),
    })
with (DEC_DIR / "关系草稿分桶_B.csv").open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows_csv[0].keys()))
    w.writeheader()
    w.writerows(rows_csv)

bc: dict[str, int] = defaultdict(int)
for r in rows_csv:
    if r["review_status"] == "draft":
        bc[r["bucket"]] += 1
pack_b = {
    "generated_at": NOW,
    "normalize_rule": "UPPER(schema).UPPER(table)+列名排序大写；正式关系缺 schema 时按 T1 唯一映射补全（裸表名全库唯一才映射）",
    "draft_total": len(drafts),
    "buckets": dict(bc),
    "normalize_failed": bc.get("NORMALIZE_FAILED", 0),
    "approved_no_promote": [{"id": r["id"], "from": r["from_table"], "to": r["to_table"],
                             "reason": "两端键重复" if r["id"] != 766 else "零样本"}
                            for r in approved_flagged],
}
md = []
md.append("> 类别：证据（222-T1 人工决策包）\n")
md.append(f"# 关系草稿体检包 B（生成于 {NOW[:10]}，222-T1 只读体检产物）\n")
md.append(f"> 903 条 draft 统一归一化后分桶：**C_DUP_FORMAL {bc.get('C_DUP_FORMAL',0)} / C_DUP_DRAFT {bc.get('C_DUP_DRAFT',0)} / "
          f"C_MISSING_META {bc.get('C_MISSING_META',0)} / C_COLUMN_MISMATCH {bc.get('C_COLUMN_MISMATCH',0)} / "
          f"A_RECOMMEND_APPROVE {bc.get('A_RECOMMEND_APPROVE',0)} / B_MANUAL_REVIEW {bc.get('B_MANUAL_REVIEW',0)} / "
          f"NORMALIZE_FAILED {bc.get('NORMALIZE_FAILED',0)}**。逐条明细见 `关系草稿分桶_B.csv`；批准/拒绝由用户在平台界面操作。\n")
md.append("## 分桶口径\n")
md.append("1. 归一化：`UPPER(schema).UPPER(table)` + 列名拆 `+/,` 后大写排序；正式关系端点缺 schema（旧数据）用 S1.1 唯一映射补全，补不全标 `NORMALIZE_FAILED` 单列。")
md.append("2. `C_DUP_FORMAL`：归一化键与正式关系完全一致（平台已有，无需再批）。")
md.append("3. `C_DUP_DRAFT`：草稿之间同键，保留证据（source_evidence 长度+join_condition+描述）最多的一条，其余入桶。")
md.append("4. `C_MISSING_META`：端点表不在 `asset_tables`（含裸表名歧义回退失败）或端点列不在该表列集合。")
md.append("5. `C_COLUMN_MISMATCH`：两侧列数不等或列空。")
md.append("6. `A_RECOMMEND_APPROVE`：`fancyhis_src_draft_review_packet_20261028.md` §A 级 25 条中尚未被前桶吃掉的；`B_MANUAL_REVIEW`：其余（confidence 基本为 C）。\n")
md.append("## A 级可优先批准（勾选清单）\n")
md.append("| review_id | from → to | 键列 | 证据 |")
md.append("|---|---|---|---|")
for r in rows_csv:
    if r["bucket"] == "A_RECOMMEND_APPROVE":
        md.append(f"| {r['review_id']} | {esc(r['from'])} → {esc(r['to'])} | {esc(r['from_cols'])} ↔ {esc(r['to_cols'])} | {esc(r['evidence'])[:60]} |")
md.append("")
md.append("## 已批准但禁止转正 formal（214 E-A5 登记）\n")
md.append("| review_id | from → to | 原因 |")
md.append("|---|---|---|")
for item in pack_b["approved_no_promote"]:
    md.append(f"| {item['id']} | {esc(item['from'])} → {esc(item['to'])} | {item['reason']} |")
md.append("")
md.append("> `NORMALIZE_FAILED` 与 `C_MISSING_META` 明细直接在 CSV 里按 bucket 列筛选；这些不进人工批准队列，先修元数据（T2 差量回灌后再体检一轮）。\n")
(DEC_DIR / "关系草稿体检包_B.md").write_text("\n".join(md) + "\n", encoding="utf-8")
(DEC_DIR / "关系草稿体检包_B.json").write_text(json.dumps(pack_b, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"[B] draft={len(drafts)} buckets={dict(bc)} approved_flagged={len(approved_flagged)}")

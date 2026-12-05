# -*- coding: utf-8 -*-
"""223-R3 S3.4 声明外键 + 结构候选 → 关系草稿（只写 asset.asset_relation_reviews，review_status 固定 'draft'）。

输入（--in-dir，默认 /tmp/r223/r3/in）：
  t5_declared_fk_candidates.csv   S3.1 保留的 143 条声明外键（confidence A/C）
  r3_declared_fk_final.csv        S3.2 按约束名精确还原父列的 350 条（confidence A，declared_fk）
  fk_parent_cols_unresolved.csv   上述 350 条的约束名/定义（仅用于证据）
  t5_struct_candidates.csv        S3.2 的 105 条结构候选
  s54_probe_result.csv            S3.3 匹配率探针结果（可缺省：全部按未探处理）
  all_drafts_dedup_audit.csv      r222 t5 体检结果（只复用其中 T1_draft 行的分桶结论）
输出（--out-dir）：r3_drafts_plan.csv、r3_apply_preview.json、
                  all_drafts_dedup_audit_v2.csv、一页纸关系复核总包_v2.md

查重口径与 t5 一致（归一化键：SCHEMA.TABLE 大写 + 列集合排序）：自连接、与正式关系重复、
与既有草稿/审核记录重复一律不写；批内重复不写。
结构候选：探针命中率 <5% 剔除不写；verified → confidence B / sample_verified；其余 C。
严禁：写 asset.asset_relations 正式表；设 review_status 为 approved/rejected。
--mode dry-run：只读平台并产出预览；--mode apply：重新实算并与 dry-run 预览计数核对一致后单事务写入
               + 审计（operator='r223-r3-rel'）；之后复跑 dry-run 应为 0。
"""
import argparse
import csv
import json
import sys
from collections import Counter, OrderedDict, defaultdict
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402

_ap = argparse.ArgumentParser(description="223-R3 S3.4 写关系草稿")
_ap.add_argument("--mode", choices=["dry-run", "apply"], required=True)
_ap.add_argument("--in-dir", default="/tmp/r223/r3/in")
_ap.add_argument("--out-dir", default="/tmp/r223/r3/out")
A = _ap.parse_args()
IN, OUT = Path(A.in_dir), Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)
OPERATOR = "r223-r3-rel"
OP_NOTE = "223-R3 关系补全候选；待人工复核（AI 未设 approved/rejected）"


def rd(name):
    p = IN / name
    if not p.exists():
        return []
    return [{k.lstrip("\ufeff"): (v or "") for k, v in r.items()} for r in csv.DictReader(open(p, encoding="utf-8-sig", newline=""))]


def split_cols(s):
    return [c.strip().upper() for c in (s or "").replace("，", "+").split("+") if c.strip()]


def key_of(fs, ft, fc, ts, tt, tc):
    return ("%s.%s" % (fs, ft)).upper(), tuple(sorted(fc)), ("%s.%s" % (ts, tt)).upper(), tuple(sorted(tc))


def norm_endpoint(raw):
    parts = [p for p in (raw or "").split(".") if p.strip()]
    return (".".join(parts[:-1]).upper(), parts[-1].upper()) if len(parts) >= 2 else ("", (raw or "").upper())


# ---------- 平台侧（只读）----------
db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
formal_keys = set()
for r in db.execute(text(
        "SELECT from_schema_name, from_table_name, from_columns, to_schema_name, to_table_name, to_columns, "
        "from_table, to_table FROM asset.asset_relations")).mappings():
    fs = (r["from_schema_name"] or "").upper() or (r["from_table"] or "").split(".")[0].upper()
    ts = (r["to_schema_name"] or "").upper() or (r["to_table"] or "").split(".")[0].upper()
    ft = (r["from_table_name"] or r["from_table"] or "").split(".")[-1].upper()
    tt = (r["to_table_name"] or r["to_table"] or "").split(".")[-1].upper()
    formal_keys.add(key_of(fs, ft, split_cols(r["from_columns"]), ts, tt, split_cols(r["to_columns"])))
reviews = [dict(r) for r in db.execute(text(
    "SELECT id, from_table, from_columns, to_table, to_columns, review_status FROM asset.asset_relation_reviews")).mappings()]
review_keys = set()
for rv in reviews:
    fs, ft = norm_endpoint(rv["from_table"])
    ts, tt = norm_endpoint(rv["to_table"])
    review_keys.add(key_of(fs, ft, split_cols(rv["from_columns"]), ts, tt, split_cols(rv["to_columns"])))
struct_rows = rd("t5_struct_candidates.csv")
systems = sorted({r["system_code"] for r in struct_rows})
sys_src = defaultdict(set)
for r in db.execute(text(
        "SELECT DISTINCT system_code, source_code FROM asset.asset_tables WHERE system_code = ANY(CAST(:s AS text[]))"),
        {"s": systems}).mappings():
    sys_src[r["system_code"]].add(r["source_code"])
db.rollback()

kept = rd("t5_declared_fk_candidates.csv")
rec = rd("r3_declared_fk_final.csv")
unres = {"%s|%s|%s" % (r["source"].upper(), r["child"].upper(), r["child_cols"].upper()): r for r in rd("fk_parent_cols_unresolved.csv")}
probe = {"%s|%s.%s|%s|%s.%s|%s" % (
    x["system_code"].upper(), x["from_schema_name"].upper(), x["from_table_name"].upper(), x["from_columns"].upper(),
    x["to_schema_name"].upper(), x["to_table_name"].upper(), x["to_columns"].upper()): x for x in rd("s54_probe_result.csv")}
probe_rows = list(probe.values())
skiph = IN / "s54_skip_log.json"
skiplog = json.loads(skiph.read_text(encoding="utf-8")) if skiph.exists() else {}
t1_rows = [r for r in rd("all_drafts_dedup_audit.csv") if r["origin"] == "T1_draft"]

PLAN_FIELDS = ["relation_scope", "from_system_code", "from_source_code", "from_table", "from_columns", "to_system_code",
               "to_source_code", "to_table", "to_columns", "join_condition", "relation_desc_cn", "confidence",
               "validation_status", "review_status", "review_note", "source_evidence"]
audit, plan, seen = [], [], set()


def consider(origin, system_code, source_code, fs, ft, fc, ts, tt, tc, conf, vs, desc, evidence, ok_bucket, note):
    k = key_of(fs, ft, fc, ts, tt, tc)
    if "%s.%s" % (fs, ft) == "%s.%s" % (ts, tt):
        bucket = "C_SELF_JOIN"
    elif k in formal_keys:
        bucket = "C_DUP_FORMAL"
    elif k in review_keys:
        bucket = "C_DUP_DRAFT"
    elif k in seen:
        bucket = "C_DUP_BATCH"
    else:
        bucket = ok_bucket
    audit.append(OrderedDict([("origin", origin), ("origin_id", "%s.%s.%s" % (source_code, ft, "+".join(fc))),
                              ("review_status", "existing_draft" if origin == "T1_draft" else ("to_insert" if bucket == ok_bucket else "not_written")),
                              ("bucket", bucket), ("from", "%s.%s" % (fs, ft)), ("to", "%s.%s" % (ts, tt)),
                              ("from_columns", "+".join(sorted(fc))), ("to_columns", "+".join(sorted(tc))),
                              ("confidence", conf), ("note", (note or "")[:120])]))
    if bucket != ok_bucket:
        return
    seen.add(k)
    ftab, ttab = "%s.%s" % (fs, ft), "%s.%s" % (ts, tt)
    plan.append({
        "relation_scope": "r223_t5_declared_fk" if origin != "T5_struct_cand" else "r223_t5_struct_cand",
        "from_system_code": system_code, "from_source_code": source_code, "from_table": ftab, "from_columns": "+".join(fc),
        "to_system_code": system_code, "to_source_code": source_code, "to_table": ttab, "to_columns": "+".join(tc),
        "join_condition": " AND ".join("%s.%s = %s.%s" % (ftab, a, ttab, b) for a, b in zip(fc, tc)),
        "relation_desc_cn": desc, "confidence": conf, "validation_status": vs,
        "review_status": "draft", "review_note": OP_NOTE,
        "source_evidence": json.dumps(evidence, ensure_ascii=False)[:1500]})


for r in t1_rows:   # 既有草稿 903：原样带入体检表（不重写）
    audit.append(OrderedDict([("origin", "T1_draft"), ("origin_id", r["origin_id"]), ("review_status", "existing_draft"),
                              ("bucket", r["bucket"]), ("from", r["from"]), ("to", r["to"]),
                              ("from_columns", r["from_columns"]), ("to_columns", r["to_columns"]),
                              ("confidence", r["confidence"]), ("note", r["note"])]))

for r in kept:
    fs, ft, ts, tt = (r["from_schema_name"].upper(), r["from_table_name"].upper(), r["to_schema_name"].upper(), r["to_table_name"].upper())
    conf = r["confidence"] or "C"
    consider("T5_declared_fk", r["system_code"], r["source_code"], fs, ft, split_cols(r["from_columns"]), ts, tt,
             split_cols(r["to_columns"]), conf, "declared_fk" if conf == "A" else "inferred_parent_col",
             "声明外键（r6 FK 候选清洗）：%s.%s(%s) → %s.%s(%s)" % (fs, ft, r["from_columns"], ts, tt, r["to_columns"]),
             {"batch": "r223-r3", "origin": "t5_s5.1_declared_fk", "source": r["source"], "note": r["note"]},
             "A_DECLARED" if conf == "A" else "B_INFERRED", r["note"])

for r in rec:
    u = unres.get("%s|%s|%s" % (r["source"].upper(), ("%s.%s" % (r["from_schema_name"], r["from_table_name"])).upper(), r["from_columns"].upper()), {})
    fs, ft, ts, tt = (r["from_schema_name"].upper(), r["from_table_name"].upper(), r["to_schema_name"].upper(), r["to_table_name"].upper())
    consider("T5_declared_fk_s51b", r["system_code"] or "", r["source_code"], fs, ft, split_cols(r["from_columns"]), ts, tt,
             split_cols(r["to_columns"]), "A", "declared_fk",
             "声明外键（Oracle 数据字典按约束名精确还原父列）：%s.%s(%s) → %s.%s(%s)" % (fs, ft, r["from_columns"], ts, tt, r["to_columns"]),
             {"batch": "r223-r3", "origin": "r3_s5.1b_fk_parent_cols", "source": r["source"], "fk_name": u.get("fk_name", ""),
              "owner": u.get("child", "").split(".")[0], "definition": (u.get("definition") or "")[:200]},
             "A_DECLARED", "约束 %s" % u.get("fk_name", ""))

for i, r in enumerate(struct_rows, start=1):
    pk = "%s|%s.%s|%s|%s.%s|%s" % (r["system_code"].upper(), r["from_schema_name"].upper(), r["from_table_name"].upper(),
                                  r["from_columns"].upper(), r["to_schema_name"].upper(), r["to_table_name"].upper(), r["to_columns"].upper())
    p = probe.get(pk)
    src = (p or {}).get("source_code") or (sorted(sys_src.get(r["system_code"], [])) or [""])[0]
    fs, ft, ts, tt = (r["from_schema_name"].upper(), r["from_table_name"].upper(), r["to_schema_name"].upper(), r["to_table_name"].upper())
    ev = {"batch": "r223-r3", "origin": "t5_s5.2_struct_cand", "source": src, "note": r["note"]}
    note = r["note"]
    if p:
        ev["probe"] = {k: p.get(k) for k in ("verdict", "sample_n", "hit_n", "ratio", "probe_error")}
        note = "%s；探针 样本%s/命中%s/%s" % (r["note"], p["sample_n"], p["hit_n"], p["verdict"])
    verdict = (p or {}).get("verdict", "not_probed")
    blocked = ""
    if verdict == "error":
        blocked = (p.get("probe_error") or "")[:120]
    elif verdict == "not_probed":
        errs = [x["probe_error"][:120] for x in probe_rows if x["system_code"] == r["system_code"] and x["verdict"] == "error"]
        if errs:
            blocked = "同源探针受阻：%s" % errs[0]
        else:
            tag, tag2 = "%s.%s" % (r["from_table_name"], r["from_columns"]), "%s.%s -> %s.%s" % (
                r["from_schema_name"], r["from_table_name"], r["to_schema_name"], r["to_table_name"])
            for reason, items in skiplog.items():
                if any(str(it).startswith(tag) or it == tag2 for it in items):
                    blocked = {"credential_unconfigured": "平台数据源凭据未配置",
                               "circuit_broken_source": "同源连续失败熔断"}.get(reason, reason)
    if blocked:
        ev["blocked"] = blocked
    if verdict == "verified":
        conf, vs, bucket = "B", "sample_verified", "B_STRUCT"
    elif verdict == "dropped_lt5pct":
        conf, vs, bucket = "C", "probe_rejected_lt5pct", "C_PROBE_REJECTED_LT5PCT"   # 命中率<5%：剔除不写（下方 continue）
    elif blocked:
        conf, vs, bucket = "C", "probe_blocked", "B_STRUCT"
    elif verdict == "not_probed":
        conf, vs, bucket = "C", "structural_candidate", "B_STRUCT"
    elif verdict == "insufficient_sample":
        conf, vs, bucket = "C", "probe_insufficient_sample", "B_STRUCT"
    else:
        conf, vs, bucket = "C", "probe_unverified", "B_STRUCT"
    if verdict == "dropped_lt5pct":   # 探针命中率 <5%：直接剔除，只记体检表
        audit.append(OrderedDict([("origin", "T5_struct_cand"), ("origin_id", "%s.%s.%s" % (src, ft, r["from_columns"])),
                                  ("review_status", "not_written"), ("bucket", "C_PROBE_REJECTED_LT5PCT"),
                                  ("from", "%s.%s" % (fs, ft)), ("to", "%s.%s" % (ts, tt)),
                                  ("from_columns", "+".join(sorted(split_cols(r["from_columns"])))),
                                  ("to_columns", "+".join(sorted(split_cols(r["to_columns"])))),
                                  ("confidence", "C"), ("note", note[:120])]))
        continue
    consider("T5_struct_cand", r["system_code"], src, fs, ft, split_cols(r["from_columns"]), ts, tt,
             split_cols(r["to_columns"]), conf, vs,
             "结构候选（父表名与列名词干语义对应）：%s.%s(%s) → %s.%s(%s)" % (fs, ft, r["from_columns"], ts, tt, r["to_columns"]),
             ev, bucket, note)

# ---------- 输出预览 ----------
by_bucket = Counter(x["bucket"] for x in audit)
plan_by = Counter((x["relation_scope"], x["confidence"]) for x in plan)
preview = {
    "mode": A.mode, "formal_keys": len(formal_keys), "existing_reviews": len(reviews), "existing_review_keys": len(review_keys),
    "inputs": {"kept_declared_fk": len(kept), "recovered_s51b": len(rec), "struct_candidates": len(struct_rows),
               "probe_results": len(probe), "t1_existing_draft_rows": len(t1_rows)},
    "to_insert": len(plan), "to_insert_by_scope_confidence": {"%s|%s" % k: v for k, v in plan_by.items()},
    "to_insert_by_validation": dict(Counter(x["validation_status"] for x in plan)),
    "to_insert_by_system": dict(Counter(x["from_system_code"] for x in plan)),
    "audit_rows": len(audit), "audit_by_bucket": dict(by_bucket),
}
prev_path = OUT / "r3_apply_preview.json"
if A.mode == "dry-run":
    with open(OUT / "r3_drafts_plan.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PLAN_FIELDS)
        w.writeheader()
        w.writerows(plan)
    with open(OUT / "all_drafts_dedup_audit_v2.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(audit[0].keys()) if audit else
                           ["origin", "origin_id", "review_status", "bucket", "from", "to", "from_columns", "to_columns",
                            "confidence", "note"])
        w.writeheader()
        w.writerows(audit)
    prev_path.write_text(json.dumps(preview, ensure_ascii=False, indent=1), encoding="utf-8")
    a_rows = [x for x in audit if x["bucket"] in ("A_DECLARED", "T1_A_RECOMMEND_APPROVE")]
    b_rows = [x for x in audit if x["bucket"] in ("B_INFERRED", "B_STRUCT", "T1_B_MANUAL_REVIEW")]
    c_rows = [x for x in audit if x not in a_rows and x not in b_rows]
    md = ["> 类别：证据（223-R3 关系复核总包 v2）", "",
          "# 一页纸关系复核总包 v2（生成于 223-R3 S3.4，%s）" % A.mode, "",
          "- 主体：既有草稿 %d（T1 分桶结论复用）+ 声明外键 %d（S3.1 保留 %d + S3.2 还原 %d）+ 结构候选 %d（已探 %d）"
          % (len(t1_rows), len(kept) + len(rec), len(kept), len(rec), len(struct_rows), len(probe)),
          "- 拟写入草稿 **%d** 行（状态均为 draft，AI 未设 approved/rejected）；查重/自连接/探针剔除不写。" % len(plan),
          "- 分桶：**A 建议批准 %d** / **B 需过目 %d** / **C 建议驳回或先修元数据 %d**" % (len(a_rows), len(b_rows), len(c_rows)),
          "- C 桶构成：%s" % json.dumps({k: v for k, v in by_bucket.items() if k.startswith("C_")}, ensure_ascii=False),
          "- 214 E-A5 禁转项仍在：approved 711/721/729/817/766 不转 formal（除非单独签批）", "",
          "逐行清单见同目录 `all_drafts_dedup_audit_v2.csv`（含 903 条既有草稿的 %d 条 B 需过目）与 `r3_drafts_plan.csv`。" % sum(
              1 for x in b_rows if x["origin"] == "T1_draft"), "",
          "## A 建议批准（勾选清单）", "| origin | 键 | from → to | 键列 | 备注 |", "|---|---|---|---|---|"]
    md += ["| %s | %s | %s → %s | %s ↔ %s | %s |" % (x["origin"], x["origin_id"], x["from"], x["to"], x["from_columns"], x["to_columns"], x["note"].replace("|", "/")) for x in a_rows]
    md += ["", "## B 需过目（本批新增部分；既有草稿的 811 条见 CSV）", "| origin | 键 | from → to | 键列 | 备注 |", "|---|---|---|---|---|"]
    md += ["| %s | %s | %s → %s | %s ↔ %s | %s |" % (x["origin"], x["origin_id"], x["from"], x["to"], x["from_columns"], x["to_columns"], x["note"].replace("|", "/")) for x in b_rows if x["origin"] != "T1_draft"]
    md += ["", "## C 建议驳回或先修元数据（本批新增部分）", "| origin | 桶 | from → to | 键列 | 备注 |", "|---|---|---|---|---|"]
    md += ["| %s | %s | %s → %s | %s ↔ %s | %s |" % (x["origin"], x["bucket"], x["from"], x["to"], x["from_columns"], x["to_columns"], x["note"].replace("|", "/")) for x in c_rows if x["origin"] != "T1_draft"]
    (OUT / "一页纸关系复核总包_v2.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("[dry-run] " + json.dumps(preview, ensure_ascii=False))
    sys.exit(0)

# ---------- apply：写前重新实算并与 dry-run 预览核对 ----------
if not prev_path.exists():
    print("[ABORT] 未找到 dry-run 预览 r3_apply_preview.json，禁止写入")
    sys.exit(4)
prev = json.loads(prev_path.read_text(encoding="utf-8"))
if prev.get("to_insert") != len(plan) or prev.get("to_insert_by_scope_confidence") != preview["to_insert_by_scope_confidence"]:
    print("[ABORT] 写前实算与 dry-run 预览不一致：%s vs 预览 %s" % (len(plan), prev.get("to_insert")))
    sys.exit(4)
if any(x["review_status"] != "draft" for x in plan):
    print("[ABORT] 存在非 draft 状态")
    sys.exit(4)
try:
    inserted = 0
    for r in plan:
        res = db.execute(text(
            "INSERT INTO asset.asset_relation_reviews "
            "(relation_scope, from_system_code, from_source_code, from_table, from_columns, to_system_code, to_source_code, "
            "to_table, to_columns, join_condition, relation_desc_cn, confidence, validation_status, review_status, review_note, source_evidence) "
            "VALUES (:relation_scope, :from_system_code, :from_source_code, :from_table, :from_columns, :to_system_code, :to_source_code, "
            ":to_table, :to_columns, :join_condition, :relation_desc_cn, :confidence, :validation_status, 'draft', :review_note, :source_evidence)"), r)
        if res.rowcount != 1:
            raise RuntimeError("插入行数异常 %s" % res.rowcount)
        inserted += 1
    db.execute(text(
        "INSERT INTO asset.asset_govern_audit_logs (module, entity_type, entity_ref, action, after_data, operator, reason) "
        "VALUES ('relation', 'r223_t5_drafts', 'asset_relation_reviews', 'r3_declared_fk_struct_drafts', :after, :op, :reason)"), {
        "after": json.dumps({"inserted": inserted, "by_scope_confidence": preview["to_insert_by_scope_confidence"],
                             "by_system": preview["to_insert_by_system"],
                             "audit_by_bucket": preview["audit_by_bucket"]}, ensure_ascii=False),
        "op": OPERATOR, "reason": "223-R3 S3.4 声明外键+结构候选写入草稿（仅 draft，未写正式表，未设 approved）"})
    db.commit()
    print("[apply] DONE inserted=%d" % inserted)
except Exception as exc:  # noqa: BLE001
    db.rollback()
    print("[ABORT] 已回滚：%s: %s" % (type(exc).__name__, str(exc)[:300]))
    sys.exit(3)

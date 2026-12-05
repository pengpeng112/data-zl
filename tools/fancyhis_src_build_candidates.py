#!/usr/bin/env python3
"""Build relation & value-domain candidates from fancyhis source scans.

Merges LINQ join edges, raw-SQL joins and entity navigations into
deduplicated relation candidates for the hisuser database (system
HIS_SOURCE), cross-checked against platform formal relations; maps source
enums and column-comment domains to value-domain candidates. Outputs local
candidate JSONs for review (no platform write here).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRATCH_DEFAULT = REPO / "_scratch/fancyhis_src"

# 平台 HIS_SOURCE 已登记的 owner（正式关系 from/to 均为 OWNER.TABLE 形态）
PLATFORM_OWNERS = {
    "COMM", "MEDREC", "LAB", "DRUG_USER", "PHARMACY", "MEDADM", "INPBILL",
    "ORDADM", "EXAM", "OUTPADM", "OUTPBILL", "INPADM", "FXHIS", "HISUSER",
}
# 新HIS 其他库位（不属 hisuser 库范围，仅记录）
NON_HIS_DBKEY_TABLES_PREFIX = ("OPEN_", "TASK_")


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def norm_cols(value: str | None) -> set[str]:
    if not value:
        return set()
    return {t.strip().upper().rstrip(",") for t in value.split(",") if t.strip()}


def relation_key(a_table: str, a_cols: set[str], b_table: str, b_cols: set[str]):
    ka = (a_table, tuple(sorted(a_cols)))
    kb = (b_table, tuple(sorted(b_cols)))
    if ka <= kb or kb <= ka:
        pass  # subset handled separately
    return tuple(sorted([ka, kb]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scratch", default=str(SCRATCH_DEFAULT))
    ap.add_argument("--output-dir", required=True)
    args = ap.parse_args()
    scratch = Path(args.scratch)
    outdir = Path(args.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    entity_scan = load_json(scratch / "fancyhis_src_entities.json")
    linq = load_json(scratch / "fancyhis_src_linq.json")
    sqlscan = load_json(scratch / "fancyhis_src_sql.json")
    resolution = load_json(scratch / "entity_owner_resolution.json")
    platform_rels = load_json(scratch / "platform_his_relations.json")

    ents = {e["class"]: e for e in entity_scan["entities"]}
    enums = {x["enum"]: x for x in entity_scan["enums"]}

    def full_name(entity: dict) -> tuple[str, str]:
        """Return (full_table_name, owner_or_None)."""
        res = resolution.get(entity["class"], {})
        owner = res.get("owner")
        if entity["schema"]:
            return f"{entity['schema']}.{entity['table']}", entity["schema"].upper()
        if owner and owner not in ("MULTI",):
            return f"{owner}.{entity['table']}", owner
        # 未命中快照 → 新HIS 在 HISUSER 下新建（推断，待 live 终验）
        return f"HISUSER.{entity['table']}", "HISUSER(inferred)"

    # ---------- 1) LINQ edges -> candidate pairs ----------
    pair_cols: dict[tuple, dict] = defaultdict(
        lambda: {"columns": defaultdict(int), "evidence": []}
    )

    def add_edge(t1, t2, c1, c2, evidence):
        pk = (min(t1, t2), max(t1, t2))
        entry = pair_cols.setdefault(pk, {"columns": defaultdict(int), "evidence": []})
        colkey = tuple(sorted([(t1, c1), (t2, c2)]))
        entry["columns"][colkey] += 1
        entry["evidence"].append(evidence)
        return pk

    linq_edges = 0
    for e in linq["edges"]:
        e1, e2 = ents.get(e["entities"][0]), ents.get(e["entities"][1])
        if not e1 or not e2:
            continue
        c1, c2 = e["columns"]
        if not c1 or not c2:
            continue
        f1, _ = full_name(e1)
        f2, _ = full_name(e2)
        if f1 == f2:
            continue
        for ev in e["evidence"]:
            add_edge(
                f1, f2, c1, c2,
                {"type": "linq_join", "file": ev["file"], "line": ev["line"],
                 "kind": ev["kind"]},
            )
        linq_edges += 1

    # ---------- 2) raw SQL joins ----------
    ods_style = re.compile(r"^(HIS|SM|JHEMR|BL|COMM|CDR|CDA|YDHL)\.")
    sql_edges = 0
    ods_pair_cols: dict[tuple, dict] = defaultdict(lambda: {"columns": defaultdict(int), "evidence": []})
    for s in sqlscan["statements"]:
        for j in s["joins"]:
            t1, t2 = j["left"]["table"], j["right"]["table"]
            c1, c2 = j["left"]["column"], j["right"]["column"]
            if ods_style.match(t1) or ods_style.match(t2):
                target = ods_pair_cols
            else:
                # normalize bare vs qualified: strip owner if not ODS style
                def strip(t):
                    if "." in t and t.split(".")[0] not in PLATFORM_OWNERS:
                        return None  # e.g. HIS.xxx ODS style handled above
                    return t
                t1n, t2n = strip(t1), strip(t2)
                if not t1n or not t2n:
                    target = ods_pair_cols
                    t1n, t2n = t1, t2
                else:
                    target = pair_cols
                t1, t2 = t1n, t2n
            if t1 == t2:
                continue
            pk = (min(t1, t2), max(t1, t2))
            entry = target[pk]
            colkey = tuple(sorted([(t1, c1), (t2, c2)]))
            entry["columns"][colkey] += 1
            entry["evidence"].append(
                {"type": "raw_sql_join", "file": s["file"], "line": s["line"],
                 "sql_sha256": s["sha256"]},
            )
            sql_edges += 1

    # ---------- 3) platform dedup index ----------
    formal = []
    for r in platform_rels:
        formal.append(
            {
                "tables": {r["from_table"].upper(), r["to_table"].upper()},
                "from": (r["from_table"].upper(), norm_cols(r["from_columns"])),
                "to": (r["to_table"].upper(), norm_cols(r["to_columns"])),
                "raw": r,
            }
        )

    def dedup_status(t1: str, cols1: set[str], t2: str, cols2: set[str]):
        """existing=同向或反向键相等; subset=正式键是候选键真子集."""
        for f in formal:
            ft1, fc1 = f["from"]
            ft2, fc2 = f["to"]
            same_dir = ft1 == t1.upper() and ft2 == t2.upper()
            rev_dir = ft1 == t2.upper() and ft2 == t1.upper()
            if not (same_dir or rev_dir):
                continue
            a, b = (fc1, fc2) if same_dir else (fc2, fc1)
            if a == cols1 and b == cols2:
                return "existing", f["raw"]
            if (a & cols1) and (b & cols2) and (a <= cols1 or b <= cols2):
                return "subset", f["raw"]
            if (a & cols1) and (b & cols2):
                return "overlapping", f["raw"]
        return None, None

    # ---------- 4) emit candidates ----------
    candidates = []
    for (t1, t2), entry in sorted(pair_cols.items()):
        # group columns into combined key sets (join on all listed pairs as one
        # composite when columns repeat across evidence)
        col_pairs = list(entry["columns"].items())
        # 合并所有出现列对为组合键描述
        cols1 = {c[0][1] for c, _ in col_pairs if c[0][0] == t1} | {
            c[1][1] for c, _ in col_pairs if c[1][0] == t1
        }
        cols2 = {c[0][1] for c, _ in col_pairs if c[0][0] == t2} | {
            c[1][1] for c, _ in col_pairs if c[1][0] == t2
        }
        status, matched = dedup_status(t1, cols1, t2, cols2)
        linq_ev = [e for e in entry["evidence"] if e["type"] == "linq_join"]
        sql_ev = [e for e in entry["evidence"] if e["type"] == "raw_sql_join"]
        # ingestability: both sides in platform-registered owners
        o1 = t1.split(".")[0]
        o2 = t2.split(".")[0]
        registered = o1 in PLATFORM_OWNERS and o2 in PLATFORM_OWNERS and o1 != "HISUSER" and o2 != "HISUSER"
        hisuser_side = o1 == "HISUSER" or o2 == "HISUSER"
        join_condition = " AND ".join(
            f"{a}.{ca} = {b}.{cb}" for (a, ca), (b, cb) in [k for k, _ in col_pairs]
        )
        candidates.append(
            {
                "from_table": t1,
                "to_table": t2,
                "from_columns": sorted(cols1),
                "to_columns": sorted(cols2),
                "join_condition": join_condition,
                "system_code": "HIS_SOURCE",
                "dialect": "oracle",
                "linq_evidence_count": len(linq_ev),
                "sql_evidence_count": len(sql_ev),
                "evidence": (linq_ev + sql_ev)[:12],
                "intake_status": status or "candidate",
                "existing_relation": matched,
                "ingestable_now": bool(registered and (status or "candidate") in ("candidate", None) and status is None),
                "hold_for_metadata": bool(hisuser_side),
                "confidence": "C",
                "risk_note": (
                    "源码静态证据（FreeSql lambda/裸SQL），未活库验证；"
                    + ("含 HISUSER 推断表（快照未收录，待元数据补采）" if hisuser_side else "")
                ),
            },
        )

    ods_candidates = []
    for (t1, t2), entry in sorted(ods_pair_cols.items()):
        col_pairs = list(entry["columns"].items())
        cols1 = {c[0][1] for c, _ in col_pairs if c[0][0] == t1} | {
            c[1][1] for c, _ in col_pairs if c[1][0] == t1
        }
        cols2 = {c[0][1] for c, _ in col_pairs if c[0][0] == t2} | {
            c[1][1] for c, _ in col_pairs if c[1][0] == t2
        }
        ods_candidates.append(
            {
                "from_table": t1,
                "to_table": t2,
                "from_columns": sorted(cols1),
                "to_columns": sorted(cols2),
                "join_condition": "; ".join(
                    f"{a}.{ca} = {b}.{cb}" for (a, ca), (b, cb) in [k for k, _ in col_pairs]
                ),
                "system_code": "DATA_CENTER",
                "evidence_count": len(entry["evidence"]),
                "evidence": entry["evidence"][:8],
                "intake_status": "candidate",
                "confidence": "C",
                "risk_note": "新HIS 经 dbkey=ODS(ods@10.10.8.216) 查询的证据（HIS./SM./JHEMR. owner 前缀），属数据中心镜像关系",
            },
        )

    # ---------- 5) value domains ----------
    vd = []
    seen_vd = set()
    # 5a. enum-typed columns
    for e in entity_scan["entities"]:
        for c in e["columns"]:
            t = (c.get("cs_type") or "").strip()
            if t in enums:
                enum = enums[t]
                members = [m for m in enum["members"] if str(m.get("description") or "").strip()]
                if not members:
                    continue
                full, owner = full_name(e)
                for m in members:
                    key = (full, c["column"], str(m["value"]))
                    if key in seen_vd:
                        continue
                    seen_vd.add(key)
                    vd.append(
                        {
                            "schema_name": full.split(".")[0],
                            "table_name": e["table"],
                            "column_name": c["column"],
                            "code": str(m["value"]),
                            "meaning": m["description"],
                            "domain_kind": "coded",
                            "evidence": {
                                "source_type": "source_code",
                                "observed_meaning": m["description"],
                                "snippet_ref": f"{enum['file']} enum {enum['enum']}.{m['name']}={m['value']}",
                                "method": "fancyhis C# 源码枚举静态提取 2026-10-28",
                                "entity_property": c["cs_prop"],
                                "table_owner_note": owner,
                            },
                        },
                    )
    # 5b. comment value domains
    for e in entity_scan["entities"]:
        for c in e["columns"]:
            doms = c.get("comment_value_domain") or []
            if not doms:
                continue
            full, owner = full_name(e)
            # require pattern: every domain value short and total distinct small
            if len(doms) > 12:
                continue
            for dm in doms:
                meaning = dm["meaning"].strip(" 	，,、<>.。；;：:（）()【】[]-—").strip()
                if not meaning or len(meaning) > 40:
                    continue
                key = (full, c["column"], dm["value"])
                if key in seen_vd:
                    continue
                seen_vd.add(key)
                vd.append(
                    {
                        "schema_name": full.split(".")[0],
                        "table_name": e["table"],
                        "column_name": c["column"],
                        "code": dm["value"],
                        "meaning": meaning,
                        "domain_kind": "coded",
                        "evidence": {
                            "source_type": "source_code",
                            "observed_meaning": meaning,
                            "snippet_ref": f"{e['file']} [Column {c['column']}] comment: {c['comment'][:80]}",
                            "method": "fancyhis C# 实体XML注释值域提取 2026-10-28",
                            "entity_property": c["cs_prop"],
                            "table_owner_note": owner,
                        },
                    },
                )

    # ---------- 6) entity table structure asset ----------
    csv_path = outdir / "fancyhis_src_entity_tables.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([
            "class", "namespace", "schema_resolved", "table", "column",
            "cs_type", "is_primary", "comment", "value_domain_hint",
            "source_file",
        ])
        for e in entity_scan["entities"]:
            full, owner = full_name(e)
            for c in e["columns"]:
                hint = "; ".join(
                    f"{d['value']}={d['meaning']}" for d in (c.get("comment_value_domain") or [])
                )
                w.writerow([
                    e["class"], e["namespace"], full.split(".")[0], e["table"],
                    c["column"], c.get("cs_type", ""), c.get("is_primary", ""),
                    c.get("comment", ""), hint, e["file"],
                ])

    summary = {
        "linq_edges_used": linq_edges,
        "sql_edges_used": sql_edges,
        "his_pair_count": len(candidates),
        "his_candidate_new": sum(1 for c in candidates if c["intake_status"] == "candidate"),
        "his_existing": sum(1 for c in candidates if c["intake_status"] == "existing"),
        "his_subset_or_overlap": sum(1 for c in candidates if c["intake_status"] in ("subset", "overlapping")),
        "ingestable_now": sum(1 for c in candidates if c["ingestable_now"]),
        "hold_for_metadata": sum(1 for c in candidates if c["hold_for_metadata"]),
        "ods_pair_count": len(ods_candidates),
        "value_domain_rows": len(vd),
    }
    (outdir / "candidates_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (outdir / "relation_candidates.json").write_text(
        json.dumps(
            {"scope": "fancyhis_src_20261028", "system_code": "HIS_SOURCE",
             "candidates": candidates},
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )
    (outdir / "relation_candidates_ods.json").write_text(
        json.dumps(
            {"scope": "fancyhis_src_20261028_ods", "system_code": "DATA_CENTER",
             "candidates": ods_candidates},
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )
    (outdir / "value_domain_candidates.json").write_text(
        json.dumps(
            {"scope": "fancyhis_src_20261028", "status_on_submit": "pending",
             "candidates": vd},
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(f"outputs -> {outdir}")


if __name__ == "__main__":
    main()

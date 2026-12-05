# -*- coding: utf-8 -*-
"""209 S4/D17 独立复核（205快照）：output_r205/r205-20260926/sources/*/objects.csv ↔ columns.csv
逐源引用完整性。与 208B R05 结论（修复后31源对象-列0孤儿、VIEW对象3569补齐）对拍。纯离线。"""
import csv
import json
from pathlib import Path

base = Path(__file__).resolve().parents[3] / "output_r205" / "r205-20260926" / "sources"

report = {"per_source": {}, "summary": {}}
tot_o = tot_c = tot_orphan_c = 0
srcs_with_orphan = []
for d in sorted(p for p in base.iterdir() if p.is_dir()):
    objs_f, cols_f = d / "objects.csv", d / "columns.csv"
    if not objs_f.exists() or not cols_f.exists():
        report["per_source"][d.name] = {"error": "missing objects/columns csv"}
        continue
    with open(objs_f, encoding="utf-8-sig", newline="") as f:
        objs = list(csv.DictReader(f))
    with open(cols_f, encoding="utf-8-sig", newline="") as f:
        cols = list(csv.DictReader(f))
    oh = objs[0].keys() if objs else []
    ch = cols[0].keys() if cols else []

    def pick(row, cands):
        for c in cands:
            if c in row and row[c]:
                return row[c]
        return ""

    okeys = {
        (pick(o, ["schema_name", "schema", "owner"]),
         pick(o, ["object_name", "table_name", "name", "table"]))
        for o in objs
    }
    okeys.discard(("", ""))
    orphan_keys = {}
    for c in cols:
        k = (pick(c, ["schema_name", "schema", "owner"]),
             pick(c, ["table_name", "object_name", "table"]))
        if k == ("", ""):
            continue
        if k not in okeys:
            orphan_keys[k] = orphan_keys.get(k, 0) + 1
    orphan_rows = sum(orphan_keys.values())
    tot_o += len(objs)
    tot_c += len(cols)
    tot_orphan_c += orphan_rows
    entry = {
        "objects": len(objs),
        "columns": len(cols),
        "object_keys": len(okeys),
        "orphan_column_keys": len(orphan_keys),
        "orphan_column_rows": orphan_rows,
        "objects_header": list(oh)[:8],
        "columns_header": list(ch)[:8],
    }
    if orphan_rows:
        entry["orphan_sample"] = [list(k) for k in list(orphan_keys)[:8]]
        srcs_with_orphan.append(d.name)
    report["per_source"][d.name] = entry

report["summary"] = {
    "source_dir_count": len(report["per_source"]),
    "objects_total": tot_o,
    "columns_total": tot_c,
    "orphan_column_rows_total": tot_orphan_c,
    "sources_with_orphan": srcs_with_orphan,
}
print(json.dumps(report, ensure_ascii=False, indent=1))

# -*- coding: utf-8 -*-
"""r220: 资产包三件套刷新（复用 217 口径：平台行权威 + 本地多余行保留 + 注记合并）。
输入：Temp/pkg_r220 平台全量导出；输出：数据资产_资产包/{tables,columns,relationships}.csv + manifest.json。
备份 .bak.20261028b（保留 217 刷新后的上午状态）。"""
import csv
import hashlib
import io
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(r"F:\python\数据资产")
PKG = BASE / "开发起步包" / "数据资产_资产包"
TMP = Path(r"C:\Users\Administrator\AppData\Local\Temp\pkg_r220")
TODAY = "20261028b"
STAMP = datetime.now(timezone.utc).isoformat()


def read_csv(path):
    with io.open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


new_tables = read_csv(TMP / "pkg_tables.csv")
new_columns = read_csv(TMP / "pkg_columns.csv")
new_rels = read_csv(TMP / "pkg_relations.csv")

for f in ["tables.csv", "columns.csv", "relationships.csv"]:
    bak = PKG / f"{f}.bak.{TODAY}"
    if not bak.exists():
        shutil.copy2(PKG / f, bak)

old_notes = {}
with io.open(PKG / "tables.csv", encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        old_notes[(r["schema"], r["table"])] = r

plat_keys = {(r["schema"], r["table"]) for r in new_tables}
n_tbl = n_kept = n_extra = 0
with io.open(PKG / "tables.csv", "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["schema", "table", "comment", "row_count_stats", "column_count",
                "domain", "grain", "pk", "confidence", "note", "source"])
    for r in new_tables:
        old = old_notes.get((r["schema"], r["table"]))
        if old:
            dom, grain, pk_ = old["domain"] or r["domain"], old["grain"] or r["grain"], old["pk"] or r["pk"]
            conf, note = old["confidence"] or r["confidence"], old["note"] or r["note"]
            src = old["source"] or "curated"
            n_kept += 1
        else:
            dom, grain, pk_, conf, note = r["domain"], r["grain"], r["pk"], r["confidence"], r["note"]
            src = "platform"
        w.writerow([r["schema"], r["table"], r["comment"], r["row_count_stats"], r["column_count"],
                    dom, grain, pk_, conf, note, src])
        n_tbl += 1
    for (sch, tbl), old in old_notes.items():
        if (sch, tbl) not in plat_keys:
            w.writerow([old["schema"], old["table"], old["comment"], old["row_count_stats"],
                        old["column_count"], old["domain"], old["grain"], old["pk"],
                        old["confidence"], old["note"], old["source"] or "local_only"])
            n_extra += 1
            n_tbl += 1

with io.open(PKG / "columns.csv", encoding="utf-8-sig", newline="") as fh:
    old_cols = list(csv.DictReader(fh))
old_col_keys = {(r["schema"], r["table"], r["column"]) for r in old_cols}
new_col_keys = {(r["schema"], r["table"], r["column"]) for r in new_columns}
n_col = 0
with io.open(PKG / "columns.csv", "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["schema", "table", "column_id", "column", "data_type", "length", "nullable", "comment"])
    for r in new_columns:
        w.writerow([r["schema"], r["table"], r["column_id"], r["column"],
                    r["data_type"], r["length"], r["nullable"], r["comment"]])
        n_col += 1
    n_col_extra = 0
    for r in old_cols:
        k = (r["schema"], r["table"], r["column"])
        if k not in new_col_keys:
            w.writerow([r["schema"], r["table"], r["column_id"], r["column"],
                        r["data_type"], r["length"], r["nullable"], r["comment"]])
            n_col_extra += 1
            n_col += 1

n_rel = 0
with io.open(PKG / "relationships.csv", "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["id", "domain", "from_table", "from_columns", "to_table", "to_columns",
                "join_condition", "cardinality", "confidence", "validation_level",
                "validation_status", "validation_metrics", "note", "validation_note"])
    for r in new_rels:
        w.writerow([r["id"], r["domain"], r["from_table"], r["from_columns"], r["to_table"],
                    r["to_columns"], r["join_condition"], r["cardinality"], r["confidence"],
                    r["validation_level"], r["validation_status"], r["validation_metrics"],
                    r["note"], r["validation_note"]])
        n_rel += 1

files_meta = []
for f in sorted(PKG.iterdir()):
    if f.name == "manifest.json" or not f.is_file():
        continue
    rows = None
    if f.suffix == ".csv" and ".bak." not in f.name:
        rows = sum(1 for _ in io.open(f, encoding="utf-8-sig")) - 1
    files_meta.append({
        "path": f.name,
        "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
        "rows": rows,
    })
manifest = {
    "generated_at": STAMP,
    "reason": "r220 新输血系统(XH_BIS_4.0)纳入：平台全量导出刷新三件套；TRANSFUSION_NEW 92表/2041列/24关系入库后同步",
    "files": files_meta,
}
with io.open(PKG / "manifest.json", "w", encoding="utf-8") as fh:
    json.dump(manifest, fh, ensure_ascii=False, indent=1)

print(json.dumps({
    "tables": n_tbl, "tables_kept_notes": n_kept, "local_only_tables": n_extra,
    "columns": n_col, "local_only_columns": n_col_extra, "relations": n_rel,
}, ensure_ascii=False))

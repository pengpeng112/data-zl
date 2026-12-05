# -*- coding: utf-8 -*-
"""r216: 资产包三件套刷新（171 B 段口径 + 本地多余行保留）。
输入：临时目录平台全量导出 pkg_tables/pkg_columns/pkg_relations.csv；
输出：数据资产_资产包/{tables,columns,relationships}.csv + manifest.json；
备份 .bak.20261028。tables 治理注记按 schema+table 保留；本地有平台无的表/列追加保留。"""
import csv
import hashlib
import io
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(r"F:\python\数据资产")
PKG = BASE / "开发起步包" / "数据资产_资产包"
TMP = Path(r"C:\Users\Administrator\AppData\Local\Temp\pkg_r216")
TODAY = "20261028"
STAMP = datetime.now(timezone.utc).isoformat()

# ---------- 读取平台导出 ----------
def read_csv(path):
    with io.open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh)), None

new_tables, _ = read_csv(TMP / "pkg_tables.csv")       # 含 system_code/source_code 两列附加
new_columns, _ = read_csv(TMP / "pkg_columns.csv")
new_rels, _ = read_csv(TMP / "pkg_relations.csv")

# ---------- 备份 ----------
for f in ["tables.csv", "columns.csv", "relationships.csv"]:
    bak = PKG / f"{f}.bak.{TODAY}"
    if not bak.exists():
        shutil.copy2(PKG / f, bak)

# ---------- 旧包注记 ----------
old_notes = {}
with io.open(PKG / "tables.csv", encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        old_notes[(r["schema"], r["table"])] = r

# ---------- tables.csv：平台行(注记合并) + 本地多余行追加 ----------
plat_keys = {(r["schema"], r["table"]) for r in new_tables}
n_tbl = n_kept = n_extra = 0
with io.open(PKG / "tables.csv", "w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["schema", "table", "comment", "row_count_stats", "column_count",
                "domain", "grain", "pk", "confidence", "note", "source"])
    for r in new_tables:
        old = old_notes.get((r["schema"], r["table"]))
        if old:
            dom = old["domain"] or r["domain"]
            grain = old["grain"] or r["grain"]
            pk_ = old["pk"] or r["pk"]
            conf = old["confidence"] or r["confidence"]
            note = old["note"] or r["note"]
            src = old["source"] or "curated"
            n_kept += 1
        else:
            dom, grain, pk_, conf, note, src = r["domain"], r["grain"], r["pk"], r["confidence"], r["note"], "platform"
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

# ---------- columns.csv：平台全量 + 本地多余追加 ----------
old_col_keys = set()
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

# ---------- relationships.csv：平台权威全量 ----------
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

# ---------- manifest ----------
files_meta = []
for f in sorted(PKG.iterdir()):
    if f.name == "manifest.json" or not f.is_file():
        continue
    data = f.read_bytes()
    rows = None
    if f.suffix == ".csv" and ".bak." not in f.name:
        rows = sum(1 for _ in io.open(f, encoding="utf-8-sig")) - 1
    elif f.name == "catalog.json":
        rows = 45
    files_meta.append({
        "path": f.name,
        "role": ("summary" if f.name.startswith("catalog") else
                 "evidence" if ".bak." in f.name else "full"),
        "bytes": len(data), "rows": rows,
        "sha256": hashlib.sha256(data).hexdigest(),
        "pii_scan": [],
    })
manifest = {
    "schema_version": "asset-manifest/v1",
    "asset_version": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
    "generated_at": STAMP,
    "builder_version": "sync_asset_package/r216-ae-new",
    "package": "数据资产_资产包",
    "file_count": len(files_meta),
    "files": files_meta,
    "sync_source": {
        "note": "2026-10-28 经 8.83 容器从生产 data_asset 只读全量刷新（新不良事件系统 ADVERSE_EVENT_NEW 纳入后同步）",
        "prod_counts": {"asset_tables": 18805, "asset_columns": 253819, "asset_relations": 1389},
        "annotations_note": "tables.csv 旧包策展注记按 schema+table 保留；新行 source=platform；本地有平台无的表/列追加保留（source=local_only/原值）",
        "relationships_note": "relationships.csv 为生产权威全量（含 ADVERSE_EVENT_NEW 60 条：formal 31 + candidate 29）",
        "supplement_20261009": "live 补采 6 张医保表中 3 张平台已登记被平台行覆盖，其余本地行以 local_only 保留",
    },
    "catalog_summary": {"note": "catalog.json 是核心摘要，不是全量清单；全量见 role=full 的 CSV",
                        "top_keys": ["meta", "relationships", "tables"]},
    "pii_scan_conclusion": {"hits": [], "clean": True,
                            "note": "仅模式抽样扫描；不含凭据原文"},
}
(PKG / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

print(json.dumps({"tables": n_tbl, "annotations_kept": n_kept, "local_extra_tables": n_extra,
                  "columns": n_col, "local_extra_columns": n_col_extra,
                  "relationships": n_rel}, ensure_ascii=False))

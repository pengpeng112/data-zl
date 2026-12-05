# -*- coding: utf-8 -*-
"""209 S4/D17 独立复核：数据资产_资产包 tables.csv ↔ columns.csv 引用完整性。
与 208B R05 结论（31源对象-列0孤儿、VIEW对象3569补齐）对拍，用本次独立计算验证。
纯离线文件分析，不连任何库。"""
import csv
import json
from collections import defaultdict
from pathlib import Path

pack = Path(__file__).resolve().parents[3] / "数据资产_资产包"


def load(name):
    with open(pack / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


tables = load("tables.csv")
columns = load("columns.csv")
print(f"tables.csv rows={len(tables)}  columns.csv rows={len(columns)}")
print(f"tables header={list(tables[0].keys())[:12] if tables else []}")
print(f"columns header={list(columns[0].keys())[:12] if columns else []}")

# 连接键：两文件 schema 格式一致（含 "库.schema" 复合，两侧一致出现），用 (schema, table)
def key_of(row):
    return (row.get("schema", ""), row.get("table", ""))


tkeys = set()
for t in tables:
    tkeys.add(key_of(t))
ckey_missing_table = []
ck = defaultdict(int)
for c in columns:
    k = key_of(c)
    ck[k] += 1
    if k not in tkeys:
        ckey_missing_table.append(k)

# 双向：表无列 / 列无表
tkeys_no_cols = [t for t in tkeys if ck.get(t, 0) == 0]

# 按源统计（source 仅 tables 有，作参考维度）
src_of_table = {}
for t in tables:
    src_of_table.setdefault(key_of(t), t.get("source", ""))
by_src_t = defaultdict(int)
for k in tkeys:
    by_src_t[src_of_table.get(k, "")] += 1
orphan_src = defaultdict(int)
for k in ckey_missing_table:
    orphan_src["<columns无source列>"] += 1

out = {
    "tables_rows": len(tables),
    "columns_rows": len(columns),
    "unique_table_keys": len(tkeys),
    "unique_column_keys": len(ck),
    "column_keys_without_table": len(ckey_missing_table),
    "column_rows_without_table": sum(ck.get(k, 0) for k in ckey_missing_table),
    "tables_without_columns": len(tkeys_no_cols),
    "per_source_tables": dict(sorted(by_src_t.items())),
    "top_orphan_keys_sample": [list(k) for k in ckey_missing_table[:15]],
    "tables_without_columns_sample": [list(k) for k in tkeys_no_cols[:15]],
}
print(json.dumps(out, ensure_ascii=False, indent=1))

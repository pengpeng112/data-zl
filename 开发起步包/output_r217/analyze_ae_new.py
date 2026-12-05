# -*- coding: utf-8 -*-
"""r216: 新不良事件系统（ADVERSE_EVENT_NEW / 10.10.8.50 adverse 库）元数据分析。
输入 ae_new_metadata.json（information_schema 采集），输出：
表分组概览 / 主键清单 / 声明外键 / 命名推断关系候选 / 视图定义摘要。只读本地文件。"""
import json
import re
from collections import defaultdict

BASE = r"F:\python\数据资产\开发起步包\output_r216"
meta = json.load(open(f"{BASE}/ae_new_metadata.json", encoding="utf-8"))

tables = {t["tname"]: t for t in meta["tables"]}
base_tables = {n: t for n, t in tables.items() if t["ttype"] == "BASE TABLE"}
views = {n: t for n, t in tables.items() if t["ttype"] == "VIEW"}
cols_by_table = defaultdict(list)
for c in meta["columns"]:
    cols_by_table[c["tname"]].append(c)

# ---- 主键 ----
pks = defaultdict(list)
for k in meta["key_usage"]:
    if k["cons"] == "PRIMARY":
        pks[k["tname"]].append((k["pos"], k["cname"]))
pk_map = {t: [c for _, c in sorted(v)] for t, v in pks.items()}

# ---- 声明外键 ----
fks = defaultdict(list)
for k in meta["key_usage"]:
    if k["rtable"]:
        fks[k["tname"]].append(k)

# ---- 表分组 ----
def group(n):
    if re.search(r"(back|copy1|_20\d{6,8}$|_bak|_old$)", n):
        return "backup/copy"
    if n.startswith("sys_") or n in ("gen_table", "gen_table_column"):
        return "platform/sys"
    if n.startswith("adverse_"):
        return "business"
    return "other"

groups = defaultdict(list)
for n in base_tables:
    groups[group(n)].append(n)

# ---- 命名推断关系候选：列 xxx_id（含 *_no 等业务键惯例单独看）匹配表主键 ----
cand = []
for tname, cols in cols_by_table.items():
    pk_cols = set(pk_map.get(tname, []))
    for c in cols:
        cn = c["cname"]
        if cn in pk_cols:
            continue
        m = re.match(r"^(.*?)_id$", cn)
        if not m:
            continue
        stem = m.group(1)
        # 目标表候选：主键列名 == 列名，或主键 == id 且表名 == stem / 表名前缀匹配
        for tt, tpk in pk_map.items():
            if tt == tname:
                continue
            if cn in tpk:
                cand.append((tname, cn, tt, cn, "exact_colname_pk", c["ccomment"] or ""))
            elif tpk == ["id"] and tt in (stem, stem.lstrip("adverse_"), f"adverse_{stem}", f"sys_{stem}"):
                cand.append((tname, cn, tt, "id", "stem_table_pk_id", c["ccomment"] or ""))

# 去重
seen = set()
uniq_cand = []
for row in cand:
    key = row[:4]
    if key not in seen:
        seen.add(key)
        uniq_cand.append(row)

out = {
    "summary": {
        "base_tables": len(base_tables), "views": len(views),
        "groups": {g: len(v) for g, v in sorted(groups.items())},
        "tables_with_pk": len(pk_map),
        "declared_fk_constraints": len(fks),
        "inferred_candidates": len(uniq_cand),
    },
    "group_tables": {g: sorted(v) for g, v in groups.items()},
    "pk_map": pk_map,
    "declared_fks": {t: [
        {"col": k["cname"], "ref": f"{k['rtable']}.{k['rcol']}", "cons": k["cons"]}
        for k in v] for t, v in fks.items()},
    "inferred_candidates": [
        {"from": f"{a}.{b}", "to": f"{c}.{d}", "how": e, "col_comment": f}
        for a, b, c, d, e, f in uniq_cand],
    "view_names": list(views),
}
json.dump(out, open(f"{BASE}/ae_new_analysis.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1, default=str)

# 控制台摘要
print(json.dumps(out["summary"], ensure_ascii=False))
print("\n-- declared FKs --")
for t, v in out["declared_fks"].items():
    for k in v:
        print(f"{t}.{k['col']} -> {k['ref']}  ({k['cons']})")
print("\n-- inferred candidates (first 60) --")
for c in out["inferred_candidates"][:60]:
    print(f"{c['from']} -> {c['to']}  [{c['how']}] {c['col_comment'][:30]}")
print("\n-- views --")
for v in meta["views"]:
    print(v["tname"], "def_len=", len(v["vdef"]))

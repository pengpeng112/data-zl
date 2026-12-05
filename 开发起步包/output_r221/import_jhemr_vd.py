# -*- coding: utf-8 -*-
"""JHEMR 值域采集结果入平台（容器内执行，读 /tmp/jhemr_vd_collected.json）。
语义：asset_column_value_domains（pending, enum）+ 每值一条 live_probe 证据；
先查后插（唯一键防重，不碰 confirmed）；GovernAuditLog 审计 + 回读。
过滤：全空码字典对不采；(null) 不作码（记 note）；distinct>50 高基数不采（本次实测无）。"""
import json
import sys

from sqlalchemy import select, text

from app.core.db import SessionLocal
from app.models.governance_base import GovernAuditLog
from app.models.value_domain import AssetColumnValueDomain, AssetColumnValueDomainEvidence

SYS = "JHEMR_VASTBASE"
SRC = "jhemr_vastbase_10_10_8_177"
OPERATOR = "jhemr-vd-collect-20261028"

data = json.load(open("/tmp/jhemr_vd_collected.json", encoding="utf-8"))

# 有效字典对（码不全空）
dict_meaning = {}
for pair_key, pairs in (data.get("dict_pairs") or {}).items():
    codes = [p[0] for p in pairs]
    if not codes or all(c == "(null)" for c in codes):
        continue
    dict_meaning[pair_key.split(".", 2)[-1].rsplit("->", 1)[0].split(".")[-1] + "@" + pair_key.split(".")[1]] = {p[0]: p[1] for p in pairs if p[0] != "(null)"}

db = SessionLocal()
existing = {}
for r in db.execute(text(
        "select system_code, source_code, coalesce(schema_name,''), table_name, column_name, code from asset.asset_column_value_domains "
        f"where system_code='{SYS}'")):
    existing[(r[0], r[1], r[2], r[3], r[4], r[5])] = True

n_ins = n_skip = n_ev = 0
skipped_cols, inserted_cols = [], []
for col_key, dist in (data.get("distributions") or {}).items():
    parts = col_key.split(".")
    if len(parts) != 3:
        continue
    schema, table, column = parts
    if dist.get("distinct_observed", 0) == 0 or dist.get("high_cardinality"):
        skipped_cols.append((col_key, "empty" if dist.get("distinct_observed", 0) == 0 else "high_cardinality"))
        continue
    values = [v for v in dist["values"] if v[0] != "(null)"]
    if not values:
        skipped_cols.append((col_key, "all_null"))
        continue
    null_note = f"含 NULL {sum(c for v, c in dist['values'] if v == '(null)')} 行" if any(v == "(null)" for v, _ in dist["values"]) else None
    method = dist.get("method", "full_group_by")
    total_rows = sum(c for _, c in dist["values"])
    meanings = dict_meaning.get(f"{column}@{table}", {})
    col_ins = 0
    for code, cnt in values:
        key = (SYS, SRC, schema, table, column, code)
        if existing.get(key):
            n_skip += 1
            continue
        row = AssetColumnValueDomain(
            system_code=SYS, source_code=SRC, schema_name=schema,
            table_name=table, column_name=column, code=code[:200],
            meaning=(meanings.get(code) or "实测取值（含义待人工/字典确认）")[:500],
            note=(f"{method}; {null_note}" if null_note else method)[:500],
            domain_kind="enum", status="pending",
        )
        db.add(row)
        db.flush()
        db.add(AssetColumnValueDomainEvidence(
            domain_id=row.id, source_type="live_probe", source_system=SYS,
            observed_meaning=(meanings.get(code) or "实测取值")[:500],
            method=method, sample_count=cnt, actor=OPERATOR,
            snippet_ref=f"行数占比基于该列全量分组（总行 {total_rows}）" if "sample" not in method else "前20万行采样",
        ))
        existing[key] = True
        n_ins += 1
        n_ev += 1
        col_ins += 1
    if col_ins:
        inserted_cols.append(f"{col_key}({col_ins})")

db.add(GovernAuditLog(
    module="value_domains", entity_type="asset_column_value_domains+evidences",
    entity_ref=SYS, action="import_pending_value_domains", operator=OPERATOR,
    reason="用户 2026-10-28 要求连接电子病历（嘉和 JHEMR）做值域采集；候选=平台元数据 349 列（编码/类型/状态/标志类短字符，剔 38 张备份表），经平台受控连接器 vastbase 只读 GROUP BY 限量采集",
    after_data={"columns_collected": len(data.get("distributions", {})), "values_inserted": n_ins,
                "evidences": n_ev, "skipped_existing": n_skip, "skipped_columns": len(skipped_cols),
                "dict_pairs_used": len(dict_meaning)}))
db.commit()

rb = {
    "total": db.scalar(text(f"select count(*) from asset.asset_column_value_domains where system_code='{SYS}'")),
    "pending": db.scalar(text(f"select count(*) from asset.asset_column_value_domains where system_code='{SYS}' and status='pending'")),
    "confirmed": db.scalar(text(f"select count(*) from asset.asset_column_value_domains where system_code='{SYS}' and status='confirmed'")),
    "columns": db.scalar(text(f"select count(distinct table_name || '.' || column_name) from asset.asset_column_value_domains where system_code='{SYS}'")),
    "evidences": db.scalar(text(f"select count(*) from asset.asset_column_value_domain_evidences e join asset.asset_column_value_domains d on d.id=e.domain_id where d.system_code='{SYS}' and e.actor='{OPERATOR}'")),
}
print(json.dumps({"inserted": n_ins, "skipped_existing": n_skip, "evidences": n_ev,
                  "inserted_cols_sample": inserted_cols[:15], "skipped_cols": skipped_cols[:15],
                  "readback": rb}, ensure_ascii=False))
db.close()

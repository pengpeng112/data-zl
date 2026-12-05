# -*- coding: utf-8 -*-
"""223-R2b 清理 r222 导入「跨字典回填」错配含义（仅回退，不写任何新含义）。

根因：output_r222/scripts/collect_vd_safe.py 第 371–380 行只按码值在任意字典命中即配含义，
不校验列与字典是否相关 → 253 行 pending 值域含义错配
（清单见 output_r223/r2b_vd_followup/audit_r222_dict_backfill_rows.md）。

处理：
  asset_column_value_domains.meaning → 占位（status 不动，仍为 pending）
  对应 evidence：observed_meaning → NULL、method 去掉 dict_source 键（保留 live_probe 采样事实）
  审计 before_data 逐行记录原含义（可逆）

用法：python r2b_clean_contaminated.py --ids-file /tmp/r223/r2b/contaminated_ids.json --mode dry-run|apply
"""
import argparse
import json
import sys
from collections import Counter

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402

PH = "实测取值（含义待人工/字典确认）"
OPERATOR = "r223-r2b-vd-clean"
DIRTY = '%"dict_source": "%'

_ap = argparse.ArgumentParser(description="223-R2b 清理跨字典回填错配含义")
_ap.add_argument("--ids-file", required=True)
_ap.add_argument("--mode", choices=["dry-run", "apply"], required=True)
A = _ap.parse_args()

items = json.load(open(A.ids_file, encoding="utf-8"))
ids = [int(x["id"]) for x in items]
want = {int(x["id"]): x["meaning"] for x in items}
db = SessionLocal()
try:
    if A.mode == "dry-run":
        db.execute(text("SET TRANSACTION READ ONLY"))
    cur = {r[0]: (r[1], r[2]) for r in db.execute(text(
        "SELECT id, meaning, status FROM asset.asset_column_value_domains "
        "WHERE id = ANY(CAST(:ids AS bigint[]))"), {"ids": ids})}
    miss = [i for i in ids if i not in cur]
    diff = [i for i in ids if i in cur and cur[i][0] != want[i]]
    notp = [i for i in ids if i in cur and cur[i][1] != "pending"]
    ev_total, ev_dirty = db.execute(text(
        "SELECT count(*), count(*) FILTER (WHERE method LIKE :d) "
        "FROM asset.asset_column_value_domain_evidences "
        "WHERE domain_id = ANY(CAST(:ids AS bigint[]))"), {"ids": ids, "d": DIRTY}).one()
    print("[dry-run] ids=%d found=%d missing=%d meaning_changed=%d not_pending=%d "
          "evidences=%d dict_source_evidences=%d"
          % (len(ids), len(cur), len(miss), len(diff), len(notp), ev_total, ev_dirty))
    print("[dry-run] by_system=%s" % dict(Counter(x["system_code"] for x in items)))
    if miss or diff or notp:
        print("[ABORT] 与清单不一致，禁止写入: missing=%s changed=%s not_pending=%s"
              % (miss[:10], diff[:10], notp[:10]))
        sys.exit(4)
    if A.mode == "dry-run":
        db.rollback()
        print("[DONE] dry-run 未写库")
        sys.exit(0)

    before = {str(i): cur[i][0] for i in ids}
    n = 0
    for i in ids:
        res = db.execute(text(
            "UPDATE asset.asset_column_value_domains SET meaning = :ph "
            "WHERE id = :id AND meaning = :m AND status = 'pending'"),
            {"ph": PH, "id": i, "m": cur[i][0]})
        if res.rowcount != 1:
            raise RuntimeError("id=%s 更新行数 %s != 1" % (i, res.rowcount))
        n += 1
    ev = db.execute(text(
        "UPDATE asset.asset_column_value_domain_evidences "
        "SET observed_meaning = NULL, method = (method::jsonb - 'dict_source')::text "
        "WHERE domain_id = ANY(CAST(:ids AS bigint[])) AND method LIKE :d"),
        {"ids": ids, "d": DIRTY}).rowcount
    db.execute(text(
        "INSERT INTO asset.asset_govern_audit_logs "
        "(module, entity_type, entity_ref, action, before_data, after_data, operator, reason) "
        "VALUES ('value_domain', 'r222_cross_dict_backfill', 'pending_meaning', "
        "'revert_cross_dict_backfill', :before, :after, :op, :reason)"), {
        "before": json.dumps(before, ensure_ascii=False),
        "after": json.dumps({"meaning_reverted": n, "evidence_fixed": ev,
                             "by_system": dict(Counter(x["system_code"] for x in items))},
                            ensure_ascii=False),
        "op": OPERATOR,
        "reason": "223-R2b：collect_vd_safe.py 跨字典回填缺陷致 253 行 pending 含义错配，"
                  "回退占位（status 不变，原含义见 before_data）"})
    db.commit()
    print("[apply] DONE meaning_reverted=%d evidence_fixed=%d" % (n, ev))
except Exception as exc:  # noqa: BLE001
    db.rollback()
    print("[ABORT] 已回滚：%s: %s" % (type(exc).__name__, str(exc)[:300]))
    sys.exit(3)

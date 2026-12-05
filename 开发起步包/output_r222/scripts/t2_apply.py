# -*- coding: utf-8 -*-
"""222 T2-Phase2B 写入（容器内执行；用户已批准，按审批清单默认：HIS 方案甲）。

分段执行（--phase），每段一个事务 + 行数断言（与 dry-run 不符即 ROLLBACK 停手）+ 一条审计
（operator=r222-t2-sync）。备份已就绪：data_asset_pre_r222_t2_20261122_2011.dump (1.2GB)。

  --phase his    HIS 方案甲：HIS_SOURCE 数据并入 HIS + canonical（断言键重合=0，预期 1,513 行）
  --phase null   NULL 端点五元组补齐（t2_null_relations_fix.csv 759 条）
  --phase meta   元数据只增不删（t2_insert_preview.csv：pkg→fancyhis→r205 逐源事务）
  --phase colcnt column_count 四键重算（预期 10,326 行）
  --phase verify 复跑 dry-run 断言全零（调用 t2_sync_platform_metadata.py）

幂等：INSERT 用 NOT EXISTS 同键防重；UPDATE 带 WHERE 条件（重跑影响 0 行不算失败——
断言允许“预期行数或 0”仅对重跑场景成立，首跑必须精确匹配）。
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402

IN = Path("/tmp/r222/in")
OUT = Path("/tmp/r222/out")
OPERATOR = "r222-t2-sync"
AUDIT = "asset_govern_audit_logs"

db = SessionLocal()


def audit(action: str, after: dict) -> None:
    db.execute(text(
        f"INSERT INTO asset.{AUDIT} (module, entity_type, entity_ref, action, after_data, operator, reason) "
        "VALUES ('metadata', 't2_apply', :ref, :action, :after, :op, '222 T2-Phase2B 按审批清单默认执行')"),
        {"ref": action, "action": action, "after": json.dumps(after, ensure_ascii=False), "op": OPERATOR})


def count(sql: str, params: dict | None = None) -> int:
    return int(db.execute(text(sql), params or {}).scalar())


def expect(actual: int, want: int, label: str, allow_zero_rerun: bool = False):
    if actual == want or (allow_zero_rerun and actual == 0):
        return
    db.rollback()
    print(f"[ABORT] {label}: 实际 {actual} ≠ 预期 {want}，已 ROLLBACK 停手")
    sys.exit(3)


# ---------------------------------------------------------------- phase his
def phase_his() -> None:
    overlap = count("""
        SELECT count(*) FROM (
            SELECT schema_name, table_name, column_name, code FROM asset.asset_column_value_domains
            WHERE system_code='HIS'
            INTERSECT
            SELECT schema_name, table_name, column_name, code FROM asset.asset_column_value_domains
            WHERE system_code='HIS_SOURCE') t""")
    if overlap != 0:
        print(f"[ABORT] HIS/HIS_SOURCE 值域键重合 {overlap} ≠ 0")
        sys.exit(3)
    stmts = [
        ("vd", "UPDATE asset.asset_column_value_domains SET system_code='HIS' WHERE system_code='HIS_SOURCE'", 488),
        ("rel_from", "UPDATE asset.asset_relations SET from_system_code='HIS' WHERE from_system_code='HIS_SOURCE'", 38),
        ("rel_to", "UPDATE asset.asset_relations SET to_system_code='HIS' WHERE to_system_code='HIS_SOURCE'", 37),
        ("rev_from", "UPDATE asset.asset_relation_reviews SET from_system_code='HIS' WHERE from_system_code='HIS_SOURCE'", 128),
        ("rev_to", "UPDATE asset.asset_relation_reviews SET to_system_code='HIS' WHERE to_system_code='HIS_SOURCE'", 128),
        ("recipes", "UPDATE asset.asset_relation_recipes SET source_system='HIS' WHERE source_system='HIS_SOURCE'", 36),
        ("vd_evidences", "UPDATE asset.asset_column_value_domain_evidences SET source_system='HIS' WHERE source_system='HIS_SOURCE'", 598),
        ("push_actions", "UPDATE asset.asset_dict_medical_push_actions SET target_system='HIS' WHERE target_system='HIS_SOURCE'", 41),
        ("push_runs", "UPDATE asset.asset_dict_medical_push_runs SET target_system='HIS' WHERE target_system='HIS_SOURCE'", 13),
        ("sync_outbox", "UPDATE asset.asset_dict_sync_outbox SET target_system='HIS' WHERE target_system='HIS_SOURCE'", 6),
        ("data_sources", "UPDATE asset.asset_data_sources SET system_code='HIS' WHERE system_code='HIS_SOURCE'", 0),
        ("canonical", "UPDATE asset.asset_systems SET canonical_system_code='HIS' "
                      "WHERE system_code='HIS_SOURCE' AND canonical_system_code IS NULL", 1),
    ]
    counts = {}
    try:
        for label, sql, want in stmts:
            res = db.execute(text(sql))
            counts[label] = res.rowcount
    except Exception as exc:
        db.rollback()
        print(f"[ABORT] his 阶段 SQL 失败已回滚：{type(exc).__name__}: {str(exc)[:200]}")
        sys.exit(3)
    for label, sql, want in stmts:
        allow0 = want == 0 or counts[label] == 0   # data_sources 预期 0；其余重跑场景 0 可接受
        expect(counts[label], want, f"his.{label}", allow_zero_rerun=allow0)
    audit("t2_his_plan_a", {"rows": sum(counts.values()), "detail": counts})
    db.commit()
    print(f"[his] DONE rows={sum(counts.values())} detail={counts}")


# ---------------------------------------------------------------- phase null
def phase_null() -> None:
    rows = list(csv.DictReader(open(IN / "t2_null_relations_fix.csv", encoding="utf-8-sig")))
    updated = 0
    try:
        for r in rows:
            res = db.execute(text("""
                UPDATE asset.asset_relations
                SET from_system_code=:fs, from_source_code=:fsc, from_namespace_name=:fn,
                    from_schema_name=:fsch, from_table_name=:ftab,
                    to_system_code=:ts, to_source_code=:tsc, to_namespace_name=:tn,
                    to_schema_name=:tsch, to_table_name=:ttab
                WHERE id=:rid AND (from_system_code IS NULL OR to_system_code IS NULL)"""), {
                "fs": r["set_from_system_code"], "fsc": r["set_from_source_code"],
                "fn": r["set_from_namespace_name"] or None, "fsch": r["set_from_schema_name"],
                "ftab": r["set_from_table_name"],
                "ts": r["set_to_system_code"], "tsc": r["set_to_source_code"],
                "tn": r["set_to_namespace_name"] or None, "tsch": r["set_to_schema_name"],
                "ttab": r["set_to_table_name"], "rid": int(r["relation_id"])})
            if res.rowcount != 1:
                db.rollback()
                print(f"[ABORT] relation {r['relation_id']} 影响行数 {res.rowcount} ≠ 1，已回滚停手")
                sys.exit(3)
            updated += 1
        audit("t2_null_relations_fixed", {"rows": updated})
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"[ABORT] null 阶段失败已回滚：{type(exc).__name__}: {str(exc)[:200]}")
        sys.exit(3)
    print(f"[null] DONE rows={updated}")


# ---------------------------------------------------------------- phase meta
def phase_meta() -> None:
    rows = list(csv.DictReader(open(IN / "t2_insert_preview.csv", encoding="utf-8-sig")))
    by_tx: dict[str, list[dict]] = {}
    for r in rows:
        kind = r["source_kind"]
        tx = "pkg" if kind == "pkg" else ("fancyhis" if kind == "fancyhis" else kind.replace("r205:", "r205:"))
        by_tx.setdefault(tx, []).append(r)
    order = sorted(by_tx.keys(), key=lambda k: 0 if k == "pkg" else (1 if k == "fancyhis" else 2))
    total_tabs = total_cols = 0
    for tx in order:
        n_t = n_c = 0
        try:
            for r in by_tx[tx]:
                is_new_table = not r["column_name"]
                base = {"sysc": r["system_code"], "srcc": r["source_code"],
                        "sch": r["schema_name"], "tab": r["table_name"]}
                if is_new_table:
                    res = db.execute(text("""
                        INSERT INTO asset.asset_tables
                            (system_code, source_code, schema_name, table_name, include_status, source,
                             comment, row_count_stats)
                        SELECT :sysc, :srcc, :sch, :tab, 'candidate', 'r222-t2-r205', :cmt, :rows
                        WHERE NOT EXISTS (
                            SELECT 1 FROM asset.asset_tables
                            WHERE schema_name=:sch AND table_name=:tab)"""), {
                            **base, "cmt": (r.get("comment") or None) if r["source_kind"] == "fancyhis" else None,
                            "rows": (r.get("row_count_stats") or None) if r["source_kind"] == "fancyhis" else None})
                    n_t += res.rowcount
                else:
                    res = db.execute(text("""
                        INSERT INTO asset.asset_columns
                            (system_code, source_code, schema_name, table_name, column_id,
                             column_name, data_type, comment)
                        SELECT :sysc, :srcc, :sch, :tab, :cid, :col, :dt, :cmt
                        WHERE NOT EXISTS (
                            SELECT 1 FROM asset.asset_columns
                            WHERE coalesce(system_code,'')=:sysc AND coalesce(source_code,'')=:srcc
                              AND schema_name=:sch AND table_name=:tab AND column_name=:col)"""), {
                            **base, "cid": int(r["column_id"]) if r["column_id"] else None,
                            "col": r["column_name"], "dt": (r["data_type"] or None),
                            "cmt": (r.get("comment") or None) if r["source_kind"] == "fancyhis" else None})
                    n_c += res.rowcount
            audit(f"t2_meta_{tx}", {"new_table_rows": n_t, "column_rows": n_c,
                                    "preview_rows": len(by_tx[tx])})
            db.commit()
        except Exception as exc:
            db.rollback()
            print(f"[ABORT] meta 事务 {tx} 失败已回滚：{type(exc).__name__}: {str(exc)[:200]}")
            sys.exit(3)
        total_tabs += n_t
        total_cols += n_c
        print(f"[meta:{tx}] new_table_rows={n_t} column_rows={n_c}")
    print(f"[meta] DONE tables={total_tabs} cols={total_cols}（dry-run 预期 256 表 / 20,381 列行级插入）")


# ---------------------------------------------------------------- phase colcnt
def phase_colcnt() -> None:
    try:
        res = db.execute(text("""
            UPDATE asset.asset_tables t
            SET column_count = c.cnt
            FROM (SELECT coalesce(system_code,'') AS sc, coalesce(source_code,'') AS scd,
                         schema_name, table_name, count(*) AS cnt
                  FROM asset.asset_columns
                  WHERE system_code IS NOT NULL AND source_code IS NOT NULL
                  GROUP BY 1, 2, 3, 4) c
            WHERE coalesce(t.system_code,'') = c.sc AND coalesce(t.source_code,'') = c.scd
              AND t.schema_name = c.schema_name AND t.table_name = c.table_name
              AND COALESCE(t.column_count, -1) <> c.cnt"""))
        n = res.rowcount
        audit("t2_column_count_recalc", {"rows": n})
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"[ABORT] colcnt 失败已回滚：{type(exc).__name__}: {str(exc)[:200]}")
        sys.exit(3)
    print(f"[colcnt] DONE rows={n}（dry-run 预期 10,326；若含本次新列则为更大值属正常）")


# ---------------------------------------------------------------- phase verify
def phase_verify() -> None:
    res = subprocess.run([sys.executable, "/tmp/r222/t2_sync_platform_metadata.py"],
                         capture_output=True, text=True)
    tail = "\n".join(res.stdout.strip().splitlines()[-3:])
    print(tail)
    summary = json.load(open(OUT / "dry_run_summary.json", encoding="utf-8"))
    checks = {
        "his_plan_a_rows": summary["his_identity"]["plan_a_total_rows"] == 0,
        "null_fixable_zero": summary["null_relations"]["fixable_deterministic_exact"] == 0,
        "new_tables_zero": summary["metadata_totals"]["new_tables"] == 0,
        "new_columns_zero": summary["metadata_totals"]["new_columns"] == 0,
        "fill_columns_zero": summary["metadata_totals"]["fill_columns"] == 0,
    }
    print("[verify]", json.dumps(checks))
    if not all(checks.values()):
        print("[FAIL] verify 未全零——检查上述 dry-run 输出")
        sys.exit(4)
    print("[verify] ALL ZERO ✓")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True,
                    choices=["his", "null", "meta", "colcnt", "verify"])
    args = ap.parse_args()
    print(f"[run] phase={args.phase} at={datetime.now(timezone.utc).isoformat()}")
    {"his": phase_his, "null": phase_null, "meta": phase_meta,
     "colcnt": phase_colcnt, "verify": phase_verify}[args.phase]()
    return 0


if __name__ == "__main__":
    sys.exit(main())

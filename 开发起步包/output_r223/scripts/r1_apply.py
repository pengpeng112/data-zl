# -*- coding: utf-8 -*-
"""223-R1 独立写入脚本（S1.3；用户 Q1/Q2/Q6 已批准；严禁复用 r222 t2_apply.py）。

分阶段（--phase）单事务 + 行数断言（不符即 ROLLBACK 停手）+ 审计 operator='r223-r1-rework'：
  meta   按源独立事务幂等插入（t2_insert_preview.csv；HIS 184/2686，JHEMR 6/12936，LIS 15/8137）
  null10 补齐 10 条 NULL 端点关系（91/487/488/489/490/491/503/504/505/506；507-511 保留）
  clean  清理 vd id=2998（先 evidences 后主行）+ 脏表 id=33715（先 120 列后 1 表；
         实测 HIS 名下 0 条分级行，121 条分级全属 ULTRASOUND id=6330，一律不动并断言完好）
  colcnt 全库 column_count 四键 LEFT JOIN 重算（含 0 列表与 NULL）
  verify 复跑 t2 干跑 + r1_audit_clean_preview 断言全零（JHEMR 6 条既有冲突除外）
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

OPERATOR = "r223-r1-rework"
db = SessionLocal()

# S1.1 干跑实测的每源预期插入行数（meta 断言基准）
EXPECT = {
    "r205:his_source_10_10_10_15": {"tables": 184, "cols": 2686},
    "r205:jhemr_vastbase_10_10_8_177": {"tables": 6, "cols": 12936},   # 163 新 + 12,773 补
    "r205:lis_sqlserver_10_10_10_73": {"tables": 15, "cols": 8137},    # 88 新 + 8,049 补
}

# S1.2 预览实测的 10 条 NULL 关系补齐值
NULL_FIX = [
    # (id, from 四元组, to 四元组, from_side_too, to_side_too)
    (91, ("JHEMR_VASTBASE", "jhemr_vastbase_10_10_8_177", "jhemr", "jhemr"),
     ("JHEMR_VASTBASE", "jhemr_vastbase_10_10_8_177", "jhemr", "jhemr"), True, True),
    (487, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"), True, True),
    (488, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"), True, True),
    (491, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"), True, True),
    (503, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"), True, True),
    (504, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"), True, True),
    (505, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"), True, True),
    (489, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     None, True, False),
    (490, ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"),
     None, True, False),
    (506, None,
     ("MOBILE_NURSING", "mobile_nursing_oracle_10_10_10_125", "LUNA_MCS_SDSEY", "LUNA_MCS_SDSEY"), False, True),
]

T33715_TAB_W = ("id=33715 AND system_code='HIS' AND source_code='his_source_10_10_10_15' "
                "AND schema_name='AnyImage.dbo' AND table_name='FXJCPT_ESB_BS25016'")
T33715_COL_W = ("system_code='HIS' AND source_code='his_source_10_10_10_15' "
                "AND schema_name='AnyImage.dbo' AND table_name='FXJCPT_ESB_BS25016'")
ULTRA_CLS_SQL = ("SELECT count(*) FROM asset.asset_ds_classifications "
                 "WHERE object_ref::text LIKE '%ultrasound_endoscopy_sqlserver_10_10_10_161%' "
                 "AND object_ref::text LIKE '%FXJCPT_ESB_BS25016%'")


def audit(action: str, after: dict) -> None:
    db.execute(text(
        "INSERT INTO asset.asset_govern_audit_logs "
        "(module, entity_type, entity_ref, action, after_data, operator, reason) "
        "VALUES ('metadata', 'r1_apply', :ref, :action, :after, :op, "
        "'223-R1 缺陷返工与元数据收口（2026-11-23 Q1/Q2/Q6 批复）')"),
        {"ref": action, "action": action, "after": json.dumps(after, ensure_ascii=False), "op": OPERATOR})


def expect(actual, want, label):
    if actual != want:
        db.rollback()
        print("[ABORT] %s: 实际 %s ≠ 预期 %s，已 ROLLBACK 停手" % (label, actual, want))
        sys.exit(3)


# ---------------------------------------------------------------- phase meta
def phase_meta(in_dir: Path, out_dir: Path) -> None:
    """集合式幂等插入：CSV 载入 TEMP 表 → 每源一条 INSERT..SELECT NOT EXISTS 反连接。
    断言语义不变：首跑精确等于干跑预期；已提交源（审计在案）重跑预期 0。"""
    rows = list(csv.DictReader(open(out_dir / "t2_insert_preview.csv", encoding="utf-8-sig")))
    done_txs = {r[0].replace("r1_meta_", "", 1) for r in db.execute(text(
        "SELECT action FROM asset.asset_govern_audit_logs "
        "WHERE operator=:op AND action LIKE 'r1_meta_%'"), {"op": OPERATOR}).fetchall()}
    if done_txs:
        print("[meta] 已提交源（幂等重跑，预期插入 0）:", sorted(done_txs))
    db.execute(text("""
        CREATE TEMP TABLE IF NOT EXISTS _r1_meta(
            source_kind text, system_code text, source_code text, schema_name text,
            table_name text, column_name text, column_id int, data_type text)"""))
    ins = [{"sk": r["source_kind"], "sysc": r["system_code"], "srcc": r["source_code"],
            "sch": r["schema_name"], "tab": r["table_name"], "col": (r["column_name"] or None),
            "cid": int(r["column_id"]) if r["column_id"] else None,
            "dt": (r["data_type"] or None) if (r["column_name"] or "").strip() else None}
           for r in rows]
    db.execute(text(
        "INSERT INTO _r1_meta(source_kind, system_code, source_code, schema_name, "
        "table_name, column_name, column_id, data_type) "
        "VALUES (:sk,:sysc,:srcc,:sch,:tab,:col,:cid,:dt)"), ins)  # executemany
    n_tmp = db.execute(text("SELECT count(*) FROM _r1_meta")).scalar()
    expect(n_tmp, len(rows), "meta.temp_rows")
    total_t = total_c = 0
    for tx in sorted(by_tx_keys(rows)):
        want = EXPECT.get(tx)
        if want is None:
            print("[skip] %s 无干跑预期（应为 0 差量源），跳过" % tx)
            continue
        already_done = tx in done_txs
        n_marker = sum(1 for r in rows if r["source_kind"] == tx and not (r["column_name"] or "").strip())
        n_colrows = sum(1 for r in rows if r["source_kind"] == tx and (r["column_name"] or "").strip())
        expect(n_marker, want["tables"], "meta.%s.markers" % tx)
        expect(n_colrows, want["cols"], "meta.%s.colrows" % tx)
        res_t = db.execute(text("""
            INSERT INTO asset.asset_tables
                (system_code, source_code, schema_name, table_name,
                 include_status, source, row_count_stats)
            SELECT DISTINCT m.system_code, m.source_code, m.schema_name, m.table_name,
                   'candidate', 'r223-r1-rework', NULL
            FROM _r1_meta m
            WHERE m.source_kind=:tx AND m.column_name IS NULL
              AND NOT EXISTS (
                SELECT 1 FROM asset.asset_tables t
                WHERE t.schema_name=m.schema_name AND t.table_name=m.table_name)"""),
            {"tx": tx})
        res_c = db.execute(text("""
            INSERT INTO asset.asset_columns
                (system_code, source_code, schema_name, table_name, column_id,
                 column_name, data_type, comment)
            SELECT m.system_code, m.source_code, m.schema_name, m.table_name,
                   m.column_id, m.column_name, m.data_type, NULL
            FROM _r1_meta m
            WHERE m.source_kind=:tx AND m.column_name IS NOT NULL
              AND NOT EXISTS (
                SELECT 1 FROM asset.asset_columns c
                WHERE c.source_code=m.source_code
                  AND upper(c.schema_name)=upper(m.schema_name)
                  AND upper(c.table_name)=upper(m.table_name)
                  AND upper(c.column_name)=upper(m.column_name))"""),
            {"tx": tx})
        n_t, n_c = res_t.rowcount, res_c.rowcount
        if already_done:
            expect(n_t, 0, "meta.%s.rerun_tables" % tx)
            expect(n_c, 0, "meta.%s.rerun_cols" % tx)
        else:
            expect(n_t, want["tables"], "meta.%s.new_tables" % tx)
            expect(n_c, want["cols"], "meta.%s.new_cols" % tx)
        audit("r1_meta_%s" % tx, {"new_table_rows": n_t, "column_rows": n_c,
                                  "preview_rows": n_marker + n_colrows, "rerun": already_done})
        db.commit()
        total_t += n_t
        total_c += n_c
        print("[meta:%s] tables=%d cols=%d rerun=%s" % (tx, n_t, n_c, already_done))
    try:
        db.execute(text("DROP TABLE IF EXISTS _r1_meta"))
        db.commit()
    except Exception:
        db.rollback()
    print("[meta] DONE tables=%d cols=%d" % (total_t, total_c))


def by_tx_keys(rows):
    return sorted({r["source_kind"] for r in rows})



# ---------------------------------------------------------------- phase null10
def phase_null10() -> None:
    updated = 0  # 按关系计数（计划断言 updated==10 指关系条数）
    side_stmts = 0
    try:
        for rid, frm, to, set_from, set_to in NULL_FIX:
            if set_from:
                res = db.execute(text("""
                    UPDATE asset.asset_relations
                    SET from_system_code=:fs, from_source_code=:fsc,
                        from_namespace_name=:fn, from_schema_name=:fsch
                    WHERE id=:rid AND from_system_code IS NULL"""),
                    {"fs": frm[0], "fsc": frm[1], "fn": frm[2], "fsch": frm[3], "rid": rid})
                if res.rowcount != 1:
                    expect(res.rowcount, 1, "null10.%d.from" % rid)
                side_stmts += res.rowcount
            if set_to:
                res = db.execute(text("""
                    UPDATE asset.asset_relations
                    SET to_system_code=:ts, to_source_code=:tsc,
                        to_namespace_name=:tn, to_schema_name=:tsch
                    WHERE id=:rid AND to_system_code IS NULL"""),
                    {"ts": to[0], "tsc": to[1], "tn": to[2], "tsch": to[3], "rid": rid})
                if res.rowcount != 1:
                    expect(res.rowcount, 1, "null10.%d.to" % rid)
                side_stmts += res.rowcount
            updated += 1  # 该关系全部侧已成功补齐
        expect(updated, 10, "null10.total")
        expect(side_stmts, 17, "null10.side_stmts")
        audit("r1_null10_relations_fixed", {"relations": updated, "side_updates": side_stmts,
              "ids": [r[0] for r in NULL_FIX], "kept_507_511": 5})
        db.commit()
    except SystemExit:
        raise
    except Exception as exc:
        db.rollback()
        print("[ABORT] null10 失败已回滚：%s: %s" % (type(exc).__name__, str(exc)[:200]))
        sys.exit(3)
    print("[null10] DONE rows=%d（507-511 共 5 条保留不动）" % updated)


# ---------------------------------------------------------------- phase clean
def phase_clean() -> None:
    try:
        cls_before = db.execute(text(ULTRA_CLS_SQL)).scalar()
        if cls_before != 121:
            expect(cls_before, 121, "clean.ultra_cls_before")
        n_ev = db.execute(text(
            "DELETE FROM asset.asset_column_value_domain_evidences WHERE domain_id=2998")).rowcount
        expect(n_ev, 1, "clean.vd2998.evidences")
        n_vd = db.execute(text(
            "DELETE FROM asset.asset_column_value_domains "
            "WHERE id=2998 AND system_code='PACS_SOURCE' "
            "AND length(code) > 40")).rowcount
        expect(n_vd, 1, "clean.vd2998.main")
        n_col = db.execute(text(
            "DELETE FROM asset.asset_columns WHERE " + T33715_COL_W)).rowcount
        expect(n_col, 120, "clean.t33715.columns")
        n_tab = db.execute(text(
            "DELETE FROM asset.asset_tables WHERE " + T33715_TAB_W)).rowcount
        expect(n_tab, 1, "clean.t33715.table")
        # 保护断言：ULTRASOUND id=6330 与其 121 条分级行零损伤
        cls_after = db.execute(text(ULTRA_CLS_SQL)).scalar()
        expect(cls_after, 121, "clean.ultra_cls_after")
        t6330 = db.execute(text(
            "SELECT count(*) FROM asset.asset_tables WHERE id=6330 "
            "AND system_code='ULTRASOUND_ENDOSCOPY' "
            "AND source_code='ultrasound_endoscopy_sqlserver_10_10_10_161'")).scalar()
        expect(t6330, 1, "clean.t6330.table_alive")
        c6330 = db.execute(text(
            "SELECT count(*) FROM asset.asset_columns WHERE source_code="
            "'ultrasound_endoscopy_sqlserver_10_10_10_161' "
            "AND table_name='FXJCPT_ESB_BS25016 '")).scalar()
        expect(c6330, 120, "clean.t6330.cols_alive")
        audit("r1_clean", {"vd2998_evidences_deleted": n_ev, "vd2998_main_deleted": n_vd,
                           "t33715_cols_deleted": n_col, "t33715_table_deleted": n_tab,
                           "ultra_cls_121_intact": cls_after, "t6330_intact": True,
                           "note": "实测 HIS 名下 0 条分级行，121 条全属 ULTRASOUND，未删任何分级行"})
        db.commit()
    except SystemExit:
        raise
    except Exception as exc:
        db.rollback()
        print("[ABORT] clean 失败已回滚：%s: %s" % (type(exc).__name__, str(exc)[:200]))
        sys.exit(3)
    print("[clean] DONE vd2998(ev=1,main=1) t33715(cols=120,table=1) ULTRA-121 完好")


# ---------------------------------------------------------------- phase colcnt
def phase_colcnt() -> None:
    try:
        res = db.execute(text("""
            WITH actual AS (
              SELECT COALESCE(system_code,'') AS sysc, COALESCE(source_code,'') AS srcc,
                     schema_name, table_name, COUNT(*)::int AS cnt
              FROM asset.asset_columns GROUP BY 1,2,3,4
            )
            UPDATE asset.asset_tables t
            SET column_count = COALESCE(a.cnt, 0)
            FROM (
              SELECT t2.id, COALESCE(a2.cnt, 0) AS cnt
              FROM asset.asset_tables t2
              LEFT JOIN actual a2
                ON a2.sysc = COALESCE(t2.system_code,'') AND a2.srcc = COALESCE(t2.source_code,'')
               AND a2.schema_name = t2.schema_name AND a2.table_name = t2.table_name
              WHERE COALESCE(t2.column_count, -1) <> COALESCE(a2.cnt, 0)
            ) a
            WHERE t.id = a.id"""))
        n = res.rowcount
        # 注：计划对 colcnt 本身无行数断言（部分漂移被补列自愈属预期演化），
        # 真正门禁 = verify 阶段复跑 drift==0
        audit("r1_column_count_recalc", {"rows": n})
        db.commit()
    except SystemExit:
        raise
    except Exception as exc:
        db.rollback()
        print("[ABORT] colcnt 失败已回滚：%s: %s" % (type(exc).__name__, str(exc)[:200]))
        sys.exit(3)
    print("[colcnt] DONE rows=%d（写前漂移 3,244 + 本次新表/补列增量）" % n)


# ---------------------------------------------------------------- phase verify
def phase_verify(out_dir: Path, out2_dir: Path) -> None:
    t0 = datetime.now()
    res = subprocess.run([sys.executable, "/tmp/r223/scripts/t2_sync_platform_metadata.py",
                          "--in-dir", "/tmp/r223/in", "--out-dir", str(out2_dir)],
                         capture_output=True, text=True)
    print("\n".join(res.stdout.strip().splitlines()[-3:]))
    s2 = json.load(open(out2_dir / "dry_run_summary.json", encoding="utf-8"))
    mt = s2["metadata_totals"]
    checks = {
        "stop_false": s2.get("stop") is False,
        "meta_new_tables_zero": mt["new_tables"] == 0,
        "meta_new_cols_zero": mt["new_columns"] == 0,
        "meta_fill_cols_zero": mt["fill_columns"] == 0,
        "conflicts_only_6_jhemr_plus_1_fancyhis": s2["metadata_totals"]["conflict_skipped"] == 7,
        "colcnt_drift_zero": s2["column_count"]["four_key_rows"] == 0,
    }
    res2 = subprocess.run([sys.executable, "/tmp/r223/scripts/r1_audit_clean_preview.py",
                           "--in-dir", "/tmp/r223/in", "--out-dir", str(out2_dir)],
                          capture_output=True, text=True)
    p2 = json.load(open(out2_dir / "r1_preview.json", encoding="utf-8"))
    checks.update({
        "null_endpoint_total_5": p2["null_endpoint_total"] == 5,
        "null_only_507_511": sorted(r["id"] for r in p2["null15"]
                                    if (r["from_system_code"] is None or r["to_system_code"] is None)
                                    ) == [507, 508, 509, 510, 511],
        "ten_fixed_have_syscode": all(
            r["from_system_code"] and r["to_system_code"]
            for r in p2["null15"] if r["id"] in (91, 487, 488, 489, 490, 491, 503, 504, 505, 506)),
        "vd2998_residual_0": len(p2["vd2998_main"]) == 0 and p2["vd2998_evidences"] == 0,
        "t33715_residual_0": (not p2["t33715_table_row"]) and p2["t33715_cols_exact"] == 0,
        "t6330_intact": p2["t6330_cols"] == 120 and p2["t6330_table_row"][0]["column_count"] == 120,
        "ultra_cls_121_intact": p2["t33715_cls_count"] == 121,
        "vd_bad_scan_now_7": p2["vd_bad_scan_count_all"] == 7,
    })
    print("[verify]", json.dumps(checks, ensure_ascii=False))
    bad = [k for k, v in checks.items() if not v]
    if bad:
        print("[FAIL] verify 未全零：%s" % bad)
        sys.exit(4)
    audit("r1_verify_all_zero", {"checks": checks, "elapsed_s": (datetime.now() - t0).total_seconds()})
    db.commit()
    print("[verify] ALL ZERO ✓（仅存 7 条 PACS JSON 码值待汇报 + JHEMR 6 条既有冲突 + fancyhis 1 条既有冲突）")


def main() -> int:
    ap = argparse.ArgumentParser(description="223-R1 apply")
    ap.add_argument("--phase", required=True,
                    choices=["meta", "null10", "clean", "colcnt", "verify"])
    ap.add_argument("--in-dir", default="/tmp/r223/in")
    ap.add_argument("--out-dir", default="/tmp/r223/out")
    ap.add_argument("--out-dir2", default="/tmp/r223/out2")
    a = ap.parse_args()
    print("[run] phase=%s at=%s" % (a.phase, datetime.now(timezone.utc).isoformat()))
    if a.phase == "meta":
        phase_meta(Path(a.in_dir), Path(a.out_dir))
    elif a.phase == "null10":
        phase_null10()
    elif a.phase == "clean":
        phase_clean()
    elif a.phase == "colcnt":
        phase_colcnt()
    else:
        phase_verify(Path(a.out_dir), Path(a.out_dir2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""224 B2-S2.4：D4 四项裁决落库 + 图谱可确定孤儿端点规范化（容器内执行）。

--mode dry-run（默认）：**只读**，输出完整清单与精确计数到 /tmp/r224/out/b2_d4_report_<mode>.json。
--mode apply：**单事务**执行（D4 已获用户 2026-12-05 拍板授权，范围仅限四项裁决 + 孤儿规范化），
  之后**复跑 dry-run 必须全部归零**。operator='r224-b2-d4'，全部修改写 GovernAuditLog。

裁决内容（授权：224 计划 §0.2 D4 + checkpoint user_approvals_20261205）：
  D4-① JHEMR 147 条 L0（method='自描述码值补义(L0)'）保留 pending —— 只验证计数并登记审计，零改；
  D4-② PACS 7 条短 JSON 枚举（id=3016–3022）保留为枚举白名单 —— 只验证存在并登记审计，零改；
  D4-③ 撤回 R3 87 条无探针证据结构草稿：
       WHERE relation_scope='r223_t5_struct_cand' AND review_status='draft'
         AND validation_status IN ('probe_insufficient_sample','probe_blocked','probe_unverified')
       断言受影响行数==87（否则整事务回滚），逐行 before_data 审计后 DELETE；
  D4-④a 既有草稿物理键复核升级 A：加载 r3_declared_fk_final.csv，按
       (from_system_code, from_source_code, upper(from_table), ordered_from_cols,
        to_system_code, to_source_code, upper(to_table), ordered_to_cols) 全字段精确匹配
       库内 review_status='draft' 行；100% 吻合者 UPDATE confidence='A',
       validation_status='declared_fk'（review_status 保持 draft！），source_evidence 追加
       约束名；不吻合者单列 b2_296_mismatch_report.csv；
  D4-④b 13 条字典确认自引用外键入 draft：读 all_drafts_dedup_audit_v2.csv 中 C_SELF_JOIN，
       核验两端表列存在且不与 asset_relations/asset_relation_reviews 重复后 INSERT
       (review_status='draft', confidence='A', validation_status='declared_fk')；
  孤儿规范化：graph_diag_raw.json 的 67 个孤儿端点，仅三类（大小写/裸表名/DOCARE owner 归属）
       且改写后在 asset_tables 精确唯一命中才 UPDATE asset_relations 端点（显示名+物理字段）；
       严禁触碰 HRP（id=507）与任何不唯一/不存在端点。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text

from app.core.db import SessionLocal
from app.models.governance_base import GovernAuditLog

IN = Path("/tmp/r224/in")
OUT = Path("/tmp/r224/out")
OUT.mkdir(parents=True, exist_ok=True)
OPERATOR = "r224-b2-d4"
STRUCT_CAND = "r223_t5_struct_cand"
PROBE_STATUSES = ("probe_insufficient_sample", "probe_blocked", "probe_unverified")
PACS_IDS = (3016, 3017, 3018, 3019, 3020, 3021, 3022)
DOCARE_OWNERS = ("MEDSURGERY", "MEDCOMM", "MEDICU")
PLACEHOLDER_MEANINGS = {"", "待人工核实", "待确认", "待补充", "未填写",
                        "实测取值（含义待人工/字典确认）"}


def parse_cols(s: str) -> tuple:
    return tuple(p.strip().upper() for p in (s or "").split("+") if p.strip())


def now_utc():
    return datetime.now(timezone.utc)


def load_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["dry-run", "apply"], default="dry-run")
    args = ap.parse_args()

    db = SessionLocal()
    rep: dict = {"mode": args.mode, "started_at": now_utc().isoformat(),
                 "d4_12_register": {}, "d4_3_withdraw": {}, "d4_4a_upgrade": {},
                 "d4_4b_self_fk": {}, "orphan_normalize": {}, "blockers": []}

    # ---------------- D4-①/②：JHEMR 147 L0 与 PACS 7 只验证 + 登记 ----------------
    l0_dist = db.execute(text(
        "SELECT d.status, COUNT(*) AS n FROM asset.asset_column_value_domains d "
        "JOIN asset.asset_column_value_domain_evidences e ON e.domain_id = d.id "
        "WHERE d.system_code='JHEMR_VASTBASE' AND e.method = '自描述码值补义(L0)' "
        "GROUP BY d.status")).mappings().all()
    l0_map = {str(r["status"]): int(r["n"]) for r in l0_dist}
    n_l0 = l0_map.get("pending", 0)
    pacs_rows = db.execute(text(
        "SELECT id, system_code, schema_name, table_name, column_name, code, status, meaning "
        f"FROM asset.asset_column_value_domains WHERE id IN {tuple(PACS_IDS)} ORDER BY id"
    )).mappings().all()
    rep["d4_12_register"] = {
        "jhemr_l0_by_status": l0_map,
        "jhemr_l0_pending_count": n_l0,
        "jhemr_l0_note": ("147 条 L0 中仍为 pending 的行数见上；confirmed 部分为用户工作台签批结果"
                          "（本人治理终态，D4-① 只约束 AI 零删改）"),
        "pacs_rows_found": [dict(r) for r in pacs_rows],
        "pacs_count": len(pacs_rows),
    }
    if len(pacs_rows) != 7:
        rep["blockers"].append(f"PACS 7 条仅找到 {len(pacs_rows)} 条（id=3016–3022），中止")
    if sum(l0_map.values()) < 147:
        rep["blockers"].append(
            f"JHEMR_VASTBASE L0 全状态计数 {sum(l0_map.values())} < 147（{l0_map}）：查询口径异常，中止")

    # ---------------- D4-③：87 条结构草稿撤回 ----------------
    w_rows = db.execute(text(
        "SELECT id, relation_scope, from_system_code, from_source_code, from_table, from_columns, "
        "to_system_code, to_source_code, to_table, to_columns, join_condition, confidence, "
        "validation_status, review_status, source_evidence "
        "FROM asset.asset_relation_reviews "
        "WHERE relation_scope='r223_t5_struct_cand' AND review_status='draft' "
        f"AND validation_status IN {tuple(PROBE_STATUSES)} ORDER BY id"
    )).mappings().all()
    rep["d4_3_withdraw"]["found"] = len(w_rows)
    rep["d4_3_withdraw"]["ids"] = [r["id"] for r in w_rows]
    if len(w_rows) != 87:
        rep["blockers"].append(
            f"D4-③ 命中 {len(w_rows)} 行 ≠ 87，apply 将拒绝（精确条件受污染，需人工核对）")

    # ---------------- D4-④a：296 既有草稿全字段复核升级 ----------------
    csv_rows = load_csv(IN / "r3_declared_fk_final.csv")
    draft_rows = db.execute(text(
        "SELECT id, relation_scope, from_system_code, from_source_code, from_table, from_columns, "
        "to_system_code, to_source_code, to_table, to_columns, confidence, validation_status, "
        "review_status, source_evidence FROM asset.asset_relation_reviews "
        "WHERE review_status='draft' ORDER BY id")).mappings().all()
    def rev_key(r, table_field="from_table"):
        return (str(r["from_system_code"] or "").upper(), str(r["from_source_code"] or "").upper(),
                str(r["from_table"] or "").upper(), parse_cols(r["from_columns"]),
                str(r["to_system_code"] or "").upper(), str(r["to_source_code"] or "").upper(),
                str(r["to_table"] or "").upper(), parse_cols(r["to_columns"]))
    draft_idx: dict[tuple, list] = defaultdict(list)
    for r in draft_rows:
        draft_idx[rev_key(r)].append(dict(r))
    match, mismatch, already = [], [], []
    for c in csv_rows:
        # 库内 from_table 存储形式为 "SCHEMA.TABLE"（223 R3 入库口径），CSV 分列存储需拼接
        ftab = f"{c['from_schema_name']}.{c['from_table_name']}".upper()
        ttab = f"{c['to_schema_name']}.{c['to_table_name']}".upper()
        ckey = (str(c["system_code"] or "").upper(), str(c["source_code"] or "").upper(),
                ftab, parse_cols(c["from_columns"]),
                str(c["system_code"] or "").upper(), str(c["source_code"] or "").upper(),
                ttab, parse_cols(c["to_columns"]))
        hits = draft_idx.get(ckey, [])
        if len(hits) == 1:
            h = hits[0]
            if h["confidence"] == "A" and h["validation_status"] == "declared_fk":
                already.append({"csv_from": ftab, "db_id": h["id"]})
            else:
                match.append({"db_id": h["id"], "csv_note": c.get("note", ""),
                              "from": ftab, "to": ttab})
        elif len(hits) > 1:
            mismatch.append({"csv_from": ftab, "csv_to": ttab,
                             "reason": f"库内多行命中({len(hits)}): ids={[h['id'] for h in hits]}"})
        else:
            mismatch.append({"csv_from": ftab, "csv_to": ttab,
                             "reason": "库内无全字段吻合的 draft 行"})
    rep["d4_4a_upgrade"] = {"csv_rows": len(csv_rows), "matched_to_upgrade": len(match),
                            "already_A_declared_fk": len(already),
                            "mismatch": mismatch,
                            "to_upgrade_ids": [m["db_id"] for m in match]}
    with open(OUT / "b2_296_mismatch_report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["csv_from", "csv_to", "reason"])
        for m in mismatch:
            w.writerow([m.get("csv_from", m.get("from", "")), m.get("csv_to", m.get("to", "")),
                        m["reason"]])

    # ---------------- D4-④b：13 条字典确认自引用外键入 draft ----------------
    audit_rows = [r for r in load_csv(IN / "all_drafts_dedup_audit_v2.csv")
                  if r.get("bucket") == "C_SELF_JOIN"]
    # 既有正式关系端点集（防重复）
    rel_set = set()
    for r in db.execute(text(
            "SELECT from_table, from_columns, to_table, to_columns "
            "FROM asset.asset_relations")).mappings().all():
        rel_set.add((str(r["from_table"] or "").upper(), parse_cols(r["from_columns"]),
                     str(r["to_table"] or "").upper(), parse_cols(r["to_columns"])))
    rev_set = set()
    for r in draft_rows:
        rev_set.add((str(r["from_table"] or "").upper(), parse_cols(r["from_columns"]),
                     str(r["to_table"] or "").upper(), parse_cols(r["to_columns"])))
    # asset_tables 端点全集（schema.table 与 table 两种形式）
    tables_all = db.execute(text(
        "SELECT system_code, schema_name, table_name FROM asset.asset_tables "
        "WHERE schema_name IS NOT NULL AND table_name IS NOT NULL")).mappings().all()
    st_pair = defaultdict(list)
    for t in tables_all:
        st_pair[(str(t["schema_name"]).upper(), str(t["table_name"]).upper())].append(
            (t["system_code"], str(t["schema_name"]).upper(), str(t["table_name"]).upper()))
    t_only = defaultdict(list)
    for t in tables_all:
        t_only[str(t["table_name"]).upper()].append(str(t["schema_name"]).upper())
    cols_have = set()
    for r in db.execute(text(
            "SELECT DISTINCT schema_name, table_name, column_name FROM asset.asset_columns "
            "WHERE column_name IS NOT NULL")).mappings().all():
        cols_have.add((str(r["schema_name"]).upper(), str(r["table_name"]).upper(),
                       str(r["column_name"]).upper()))
    self_fk_plan, self_fk_block = [], []
    for r in audit_rows:
        segs = str(r["from"] or "").upper().split(".")
        segs_t = str(r["to"] or "").upper().split(".")
        # 端点三段=SYSTEM.SCHEMA.TABLE 或两段=SCHEMA.TABLE；库内 from_table 存 "SCHEMA.TABLE"
        if len(segs) == 3:
            sysc_hint, sch, tab = segs
        elif len(segs) == 2:
            sch, tab = segs
            sysc_hint = None
        else:
            self_fk_block.append({**r, "reason": f"端点 {r['from']} 段数异常"})
            continue
        fsch_ftab = f"{sch}.{tab}"
        tsch_ttab = ".".join(segs_t[-2:])
        fcols, tcols = parse_cols(r["from_columns"]), parse_cols(r["to_columns"])
        note = str(r.get("note") or "")
        if fsch_ftab != tsch_ttab:
            self_fk_block.append({**r, "reason": "非自引用端点"})
            continue
        pair = (sch, tab)
        if not st_pair.get(pair):
            self_fk_block.append({**r, "reason": f"端点 {fsch_ftab} 不在 asset_tables"})
            continue
        missing_cols = [c for c in set(fcols) | set(tcols)
                        if (sch, tab, c) not in cols_have]
        if missing_cols:
            self_fk_block.append({**r, "reason": f"列缺失于 asset_columns: {missing_cols}"})
            continue
        if (fsch_ftab, fcols, tsch_ttab, tcols) in rel_set:
            self_fk_block.append({**r, "reason": "已存在于正式 asset_relations"})
            continue
        if (fsch_ftab, fcols, tsch_ttab, tcols) in rev_set:
            self_fk_block.append({**r, "reason": "已存在于 review 草稿"})
            continue
        if sysc_hint and st_pair[pair][0][0].upper() != sysc_hint:
            self_fk_block.append({**r, "reason":
                                  f"系统段 {sysc_hint} 与平台登记 {st_pair[pair][0][0]} 不一致"})
            continue
        self_fk_plan.append({"from_table": fsch_ftab, "from_columns": "+".join(fcols),
                             "to_table": tsch_ttab, "to_columns": "+".join(tcols),
                             "system_code": st_pair[pair][0][0],
                             "source_evidence": note, "join_condition":
                             f"{' + '.join(fcols)} = {' + '.join(tcols)}"})
    rep["d4_4b_self_fk"] = {"audit_c_self_join": len(audit_rows),
                            "planned_insert": len(self_fk_plan),
                            "plan": self_fk_plan, "blocked": self_fk_block}
    if len(audit_rows) != 13:
        rep["blockers"].append(f"C_SELF_JOIN 命中 {len(audit_rows)} 条 ≠ 13，apply 将拒绝")

    # ---------------- 图谱可确定孤儿端点规范化 ----------------
    diag = json.load(open(IN / "graph_diag_raw.json", encoding="utf-8"))
    orphans = diag["details"]["orphan_references"]
    orphan_names = [o["t"] for o in orphans]
    st_exact = {f"{s}.{t}": hits for (s, t), hits in st_pair.items()}  # 精确唯一命中索引
    def unique_hit(new_name: str):
        hits = st_exact.get(new_name)
        return hits[0] if hits and len(hits) == 1 else None
    rewrites: dict[str, str] = {}
    skip_orphan = []
    for t in orphan_names:
        cand = None
        if t.upper() in st_exact and unique_hit(t.upper()):
            cand = t.upper()                      # 大小写规范化
        elif "." not in t:
            hits = t_only.get(t.upper(), [])
            if len(hits) == 1:
                u = unique_hit(f"{hits[0]}.{t.upper()}")
                if u:
                    cand = f"{u[1]}.{u[2]}"       # 裸表名 → 唯一 schema 命中
        elif t.upper().startswith("DOCARE."):
            tab = t.split(".", 1)[1].upper()
            hits = [(s, tb) for (s, tb) in st_pair if tb == tab and s in DOCARE_OWNERS]
            if len(hits) == 1:
                u = unique_hit(f"{hits[0][0]}.{tab}")
                if u:
                    cand = f"{u[1]}.{u[2]}"       # DOCARE owner → MEDSURGERY/MEDCOMM/MEDICU
        if cand and cand != t:
            rewrites[t] = cand
        else:
            skip_orphan.append(t)
    # 找受影响的正式关系行（禁触 HRP id=507）
    affected = []
    names = list(rewrites)
    if names:
        for r in db.execute(text(
                "SELECT id, from_table, to_table, from_system_code, from_source_code, "
                "from_schema_name, from_table_name, to_system_code, to_source_code, to_schema_name, "
                "to_table_name FROM asset.asset_relations "
                "WHERE from_table = ANY(:names) OR to_table = ANY(:names) ORDER BY id"),
                {"names": names}).mappings().all():
            d = dict(r)
            if d["id"] == 507 or "HRP" in str(d.get("from_system_code") or "").upper() \
                    or "HRP" in str(d.get("to_system_code") or "").upper():
                skip_orphan.append(f"id={d['id']}(HRP 禁触)")
                continue
            affected.append(d)
    orphan_plan = []
    for d in affected:
        chg = {}
        for side in ("from", "to"):
            old = d[f"{side}_table"]
            if old in rewrites:
                new = rewrites[old]
                ns, tb = new.split(".", 1)
                old_sys = d[f"{side}_system_code"]
                hits = st_exact.get(new)
                if hits and len(hits) == 1 and (not old_sys or old_sys.upper() == hits[0][0].upper()):
                    chg[f"{side}_table"] = {"old": old, "new": new,
                                            "old_schema": d[f"{side}_schema_name"],
                                            "old_table_name": d[f"{side}_table_name"]}
                else:
                    chg[f"{side}_table"] = {"old": old, "new": None,
                                            "reason": f"system/source 不一致({old_sys} vs {hits})"}
        if any(v.get("new") for v in chg.values()):
            orphan_plan.append({"id": d["id"], "changes": chg})
    rep["orphan_normalize"] = {"orphan_total": len(orphan_names),
                               "rewritable": len(rewrites),
                               "affected_relations": len(orphan_plan),
                               "plan": orphan_plan,
                               "unresolved_orphans": skip_orphan}

    # ---------------- 汇总输出 ----------------
    rep["finished_at"] = now_utc().isoformat()
    rep["blockers"] = rep.get("blockers", [])
    (OUT / f"b2_d4_report_{args.mode}.json").write_text(
        json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: {kk: (vv if not isinstance(vv, (list, dict)) else
                              f"<{type(vv).__name__} len={len(vv)}>")}
                      for k, v in rep.items() if isinstance(v, dict)
                      for kk, vv in v.items()} if False else {
        "D4_3_found": rep["d4_3_withdraw"]["found"],
        "D4_4a_to_upgrade": rep["d4_4a_upgrade"]["matched_to_upgrade"],
        "D4_4a_mismatch": len(rep["d4_4a_upgrade"]["mismatch"]),
        "D4_4b_planned": rep["d4_4b_self_fk"]["planned_insert"],
        "orphan_affected": rep["orphan_normalize"]["affected_relations"],
        "orphan_unresolved": len(rep["orphan_normalize"]["unresolved_orphans"]),
        "blockers": rep["blockers"]}, ensure_ascii=False, indent=1))

    if args.mode == "dry-run":
        db.close()
        print("[DONE] dry-run：未写库")
        return 0
    if rep["blockers"]:
        print(f"[abort] 存在阻断项 {rep['blockers']}，拒绝 apply")
        db.close()
        return 2

    # ================= apply：单事务 =================
    try:
        before_all = {"withdraw": [dict(r) for r in w_rows],
                      "orphan": orphan_plan}
        # D4-①② 登记
        db.add(GovernAuditLog(
            module="value_domain", entity_type="vd_ruling", entity_ref="JHEMR+PACS",
            action="d4_ruling_register", before_data=None,
            after_data={"jhemr_l0_pending": rep["d4_12_register"]["jhemr_l0_pending_count"],
                        "pacs_ids_whitelist": list(PACS_IDS),
                        "pacs_rows": rep["d4_12_register"]["pacs_rows_found"]},
            operator=OPERATOR, reason="D4-①/② 保留裁决登记：JHEMR 147 L0 保持 pending；PACS 7 条(id=3016–3022)枚举白名单，零删改"))
        # D4-③ 撤回 87
        ids87 = [r["id"] for r in w_rows]
        if ids87:
            deleted = db.execute(text(
                "DELETE FROM asset.asset_relation_reviews WHERE id = ANY(:ids)"),
                {"ids": ids87}).rowcount
            if deleted != 87:
                raise RuntimeError(f"D4-③ 删除 {deleted} 行 ≠ 87，回滚")
        # D4-④a 升级
        up_ids = [m["db_id"] for m in match]
        for m in match:
            db.execute(text(
                "UPDATE asset.asset_relation_reviews SET confidence='A', "
                "validation_status='declared_fk', source_evidence = "
                "COALESCE(source_evidence || '；', '') || :ev, updated_at = :ts "
                "WHERE id = :id AND review_status='draft'"),
                {"ev": m["csv_note"][:200], "id": m["db_id"], "ts": now_utc()})
        # D4-④b 插入 13
        for p in self_fk_plan:
            db.execute(text(
                "INSERT INTO asset.asset_relation_reviews (relation_scope, from_system_code, "
                "from_source_code, from_table, from_columns, to_system_code, to_source_code, "
                "to_table, to_columns, join_condition, confidence, validation_status, "
                "review_status, source_evidence, created_at, updated_at) VALUES ("
                "'r223_t5_declared_fk', :sysc, :sysc, :ft, :fc, :sysc, :sysc, :tt, :tc, :jc, "
                "'A', 'declared_fk', 'draft', :ev, :ts, :ts)"),
                {"sysc": p["system_code"], "ft": p["from_table"], "fc": p["from_columns"],
                 "tt": p["to_table"], "tc": p["to_columns"], "jc": p["join_condition"],
                 "ev": p["source_evidence"][:400], "ts": now_utc()})
        # 孤儿规范化
        for o in orphan_plan:
            sets, params = [], {"id": o["id"], "ts": now_utc()}
            for key, v in o["changes"].items():
                if not v.get("new"):
                    continue
                side = key[:-len("_table")] if key.endswith("_table") else key
                ns, tb = v["new"].split(".", 1)
                sets.append(f"{side}_table = :{side}_new")
                params[f"{side}_new"] = v["new"]
                sets.append(f"{side}_schema_name = :{side}_sch")
                params[f"{side}_sch"] = ns
                sets.append(f"{side}_table_name = :{side}_tb")
                params[f"{side}_tb"] = tb
            if sets:
                db.execute(text(
                    f"UPDATE asset.asset_relations SET {', '.join(sets)}, updated_at = :ts "
                    f"WHERE id = :id"), params)
        db.add(GovernAuditLog(
            module="relation", entity_type="relation_review", entity_ref="r224-b2-d4",
            action="d4_data_rulings_apply", before_data=before_all,
            after_data={"withdrawn_87": ids87, "upgraded_A": up_ids,
                        "inserted_self_fk": len(self_fk_plan),
                        "orphan_rewritten": orphan_plan},
            operator=OPERATOR,
            reason="224 B2 D4 裁决落库：87 撤回（before 可逆）/296 升A/13 自引用入 draft/孤儿端点唯一命中规范化"))
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"[abort] apply 失败已回滚：{type(exc).__name__}: {str(exc)[:300]}")
        db.close()
        return 3
    db.close()
    print(f"[DONE] apply：撤回{len(ids87)} 升级{len(up_ids)} 自引用+{len(self_fk_plan)} "
          f"孤儿改写{len(orphan_plan)}；请复跑 dry-run 验证全部归零")
    return 0


if __name__ == "__main__":
    sys.exit(main())

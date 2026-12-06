"""222 T3-S3.4/S3.5 值域安全导入器（容器内执行）。

--mode dry-run（默认）：**只读平台 + 只读采集结果文件，不执行任何 DML**，输出 t3_import_preview.md。
--mode apply --confirm-token <用户批复原文编号>：S3.5 写库（须用户点名批准；写前先按 222 S2.4 方式备份）。
--backfill-placeholder（叠加于 dry-run/apply）：仅定位库内既有 `status='pending'` 且 meaning 属
  占位集合（空/待人工核实/待确认/待补充/未填写/实测取值（含义待人工/字典确认））的行，将采集数据中
  **合法锚定**（dict_source 三段 + evidence_type=dict_table）的 dict_meaning 单事务更新进 meaning，
  并建 Version + Evidence(source_type='dict_table') + 审计(action='backfill_placeholder'，含
  before_data/after_data)；严禁修改 confirmed / 非占位 / deprecated 行；apply 后复跑 dry-run 必须
  planned=0。

处理规则（222 §4-S3.4 + 224 B2-S2.2 硬防线）：
  - 剔除 (null)/空值行、高基数列、PII 作废列（collect 已标 skipped，这里再兜底一道值过滤）；
  - **无锚定含义拒绝**：dict_meaning 非空但 evidence_type≠dict_table 或 dict_source 非三段
    合法字典路径时，拒绝写入该含义（回落占位）并计入 skip["unanchored_meaning_rejected"]；
  - 与已有值域撞键（同 system+source+schema+table+column+code，**含 confirmed**）一律跳过；
  - 含义只来自显式锚定字典对照，没有就写"实测取值（含义待人工/字典确认）"；
  - 写库（apply）：每源一个事务写 pending + 每值一条 live_probe（业务列）或 dict_table（字典表）证据
    + asset_govern_audit_logs（operator=r222-t3-vd-batch1）→ 复跑 dry-run 插入数为 0。

用法：
  docker exec data-asset-api python /tmp/r222/import_vd_safe.py --source TRANSFUSION_NEW            # dry-run
  docker exec data-asset-api python /tmp/r222/import_vd_safe.py --source TRANSFUSION_NEW \
      --mode apply --confirm-token "批准T3采集2026xxxx"                                              # 获批后
  docker exec data-asset-api python /tmp/r222/import_vd_safe.py --source MOBILE_NURSING \
      --backfill-placeholder [--mode apply --confirm-token "..."]                                   # 占位补义
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, "/app")
from app.core.db import SessionLocal, engine  # noqa: E402
from app.models.governance_base import GovernAuditLog
from app.models.value_domain import (
    AssetColumnValueDomain,
    AssetColumnValueDomainEvidence,
    AssetColumnValueDomainVersion,
)
from sqlalchemy import select, text

OUT = Path("/tmp/r222/out")
ID18 = re.compile(r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
ID15 = re.compile(r"\b\d{6}\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}\b")
PHONE = re.compile(r"1[3-9]\d{9}")
HAN_2_4 = re.compile(r"^[\u4e00-\u9fff]{2,4}$")
PLACEHOLDER = "实测取值（含义待人工/字典确认）"
# 占位集合：空/约定占位词/222 批次占位（回填只针对这些行）
PLACEHOLDER_MEANINGS = {"", "待人工核实", "待确认", "待补充", "未填写", PLACEHOLDER}


def is_anchored_meaning(row: dict, is_dict_table: bool) -> tuple[bool, str, str]:
    """校验行级含义锚定。返回 (是否合法锚定, meaning, dict_source)。

    合法 = dict_meaning 非空时，必须有 evidence_type=dict_table 且 dict_source 为
    三段非空字典路径（SCHEMA.TABLE.CODE_COL）；无含义的行不算拒绝，按占位入库。"""
    meaning = str(row.get("dict_meaning") or "").strip()
    dsrc = str(row.get("dict_source") or "").strip()
    is_dict_evidence = bool(dsrc) or is_dict_table
    parts = dsrc.split(".") if dsrc else []
    anchored = is_dict_evidence and len(parts) == 3 and all(p.strip() for p in parts)
    return anchored, meaning, (dsrc if anchored else "")


def snapshot_of(dom) -> dict:
    """与平台 value_domain_service.snapshot_of 同构的行快照。"""
    return {"code": dom.code, "meaning": dom.meaning, "note": dom.note,
            "domain_kind": dom.domain_kind, "scope_condition": dom.scope_condition,
            "status": dom.status, "conflict_status": dom.conflict_status}


def run_backfill(db, data: dict, args) -> int:
    """--backfill-placeholder：仅把库内 `pending + 占位 meaning` 行更新为采集侧**合法锚定**含义。

    - 严禁修改 confirmed / 非占位 / deprecated 行（定位条件 + apply 前行级二次校验双防线）；
    - 单事务：每行 UPDATE meaning + Version + Evidence(dict_table) + 汇总审计（逐行 before 可逆）；
    - apply 后复跑 dry-run 必须 planned=0（占位行已被补义，不再匹配定位条件）。"""
    now = datetime.now(UTC)
    # 1) 采集侧：仅收合法锚定含义（dict_source 三段 + dict_table 证据）
    anchor_map: dict[tuple, dict] = {}
    rej = 0
    for entry in data["results"]:
        sch, tab, col = entry["schema"], entry["table"], entry["column"]
        for row in entry.get("values") or []:
            anchored, meaning, dsrc = is_anchored_meaning(row, bool(entry.get("is_dict_table")))
            if meaning and not anchored:
                rej += 1
                continue
            if not anchored:
                continue
            v = row.get("v")
            v_str = "" if v is None else str(v).strip()
            if v_str:
                anchor_map[(sch, tab, col, v_str)] = {"meaning": meaning, "dict_source": dsrc}
    # 2) 库内定位（只读）：pending 且 meaning 属占位集合
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        rows = conn.execute(text(
            "SELECT id, source_code, schema_name, table_name, column_name, code, meaning "
            "FROM asset.asset_column_value_domains "
            "WHERE system_code = :s AND status = 'pending'"), {"s": args.source}).mappings().all()
    plan = []
    for r in rows:
        m = (r["meaning"] or "").strip()
        if m not in PLACEHOLDER_MEANINGS:
            continue
        hit = anchor_map.get((r["schema_name"], r["table_name"], r["column_name"], r["code"]))
        if not hit or hit["meaning"] == m:
            continue
        plan.append({"id": r["id"], "source_code": r["source_code"] or args.source,
                     "schema_name": r["schema_name"], "table_name": r["table_name"],
                     "column_name": r["column_name"], "code": r["code"],
                     "before": m, "after": hit["meaning"][:120],
                     "dict_source": hit["dict_source"]})
    report = {"generated_at": now.isoformat(), "source": args.source, "mode": args.mode,
              "backfill_placeholder": True,
              "placeholder_rows_scanned": len(rows),
              "anchor_meanings_in_collected": len(anchor_map),
              "unanchored_meaning_rejected_in_collected": rej,
              "planned_rows": len(plan),
              "plan": plan}
    (OUT / f"t3_backfill_plan_{args.source}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# T3 占位补义预览：{args.source}（mode={args.mode}，{report['generated_at'][:19]}）", "",
          f"- 扫描 pending 行 {report['placeholder_rows_scanned']}；采集侧锚定含义 "
          f"{report['anchor_meanings_in_collected']} 组（无锚定拒绝 {rej}）；拟补义 **{report['planned_rows']}** 行", "",
          "| id | 表.列 | 码 | 占位→补义 | dict_source |", "|---|---|---|---|---|"]
    md += [f"| {p['id']} | {p['schema_name']}.{p['table_name']}.{p['column_name']} | {p['code']} "
           f"| {p['before']}→{p['after']} | {p['dict_source']} |" for p in plan]
    (OUT / f"t3_backfill_preview_{args.source}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"[backfill] {args.source}: scanned={report['placeholder_rows_scanned']} "
          f"anchors={report['anchor_meanings_in_collected']} planned={len(plan)} rej={rej}")
    if args.mode != "apply":
        print("[DONE] dry-run：未写库")
        return 0
    # 3) apply：单事务 + 行级二次校验（防竞态误改非占位行）
    try:
        updated = 0
        for p in plan:
            dom = db.get(AssetColumnValueDomain, p["id"])
            if dom is None or dom.status != "pending":
                continue
            if (dom.meaning or "").strip() not in PLACEHOLDER_MEANINGS:
                continue
            db.add(AssetColumnValueDomainEvidence(
                domain_id=dom.id, source_type="dict_table", source_system=args.source,
                observed_meaning=p["after"],
                method=json.dumps({"dict_source": p["dict_source"], "mode": "backfill_placeholder"},
                                  ensure_ascii=False)[:200],
                observed_at=now, actor=args.operator, snippet_ref=None))
            dom.meaning = p["after"]
            dom.updated_at = now
            last_no = db.scalar(
                select(AssetColumnValueDomainVersion.version_no)
                .where(AssetColumnValueDomainVersion.domain_id == dom.id)
                .order_by(AssetColumnValueDomainVersion.version_no.desc()).limit(1))
            ver = AssetColumnValueDomainVersion(
                domain_id=dom.id, version_no=(last_no or 0) + 1, snapshot=snapshot_of(dom),
                change_reason="backfill_placeholder", evidence_ref=p["dict_source"],
                actor=args.operator, created_at=now)
            db.add(ver)
            db.flush()
            dom.current_version_id = ver.id
            updated += 1
        db.add(GovernAuditLog(
            module="value_domain", entity_type="vd_batch_import", entity_ref=args.source,
            action="backfill_placeholder",
            before_data={"rows": [{"id": p["id"], "meaning": p["before"]} for p in plan]},
            after_data={"rows": [{"id": p["id"], "meaning": p["after"], "dict_source": p["dict_source"]}
                                  for p in plan],
                        "updated": updated, "token": args.confirm_token[:80]},
            operator=args.operator,
            reason="224 B2-S2.3 占位行锚定含义回填（仅 pending+占位 meaning，status 不变）"))
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"[abort] 回填写库失败已回滚：{type(exc).__name__}: {str(exc)[:200]}")
        db.close()
        return 3
    print(f"[DONE] backfill apply：补义 {updated} 行 + 版本/证据/审计；请复跑 dry-run 验证 planned=0")
    return 0


def main() -> int:
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--mode", choices=["dry-run", "apply"], default="dry-run")
    ap.add_argument("--confirm-token", default="")
    ap.add_argument("--operator", default="r222-t3-vd-batch1", help="审计与证据操作者标识")
    ap.add_argument("--out-dir", default=str(OUT), help="采集输入与预览输出目录（默认 /tmp/r222/out）")
    ap.add_argument("--backfill-placeholder", action="store_true", dest="backfill",
                    help="占位补义模式：仅更新库内 pending+占位 meaning 行为合法锚定含义")
    args = ap.parse_args()
    OUT = Path(args.out_dir)
    OUT.mkdir(parents=True, exist_ok=True)
    if args.mode == "apply" and not args.confirm_token:
        print("[abort] apply 模式必须 --confirm-token <用户批复原文编号>")
        return 2

    data_path = OUT / f"collected_{args.source}.json"
    if not data_path.exists():
        print(f"[abort] 无采集结果: {data_path}")
        return 2
    data = json.load(open(data_path, encoding="utf-8"))

    db = SessionLocal()
    if args.backfill:
        try:
            return run_backfill(db, data, args)
        finally:
            db.close()
    with engine.connect() as conn:   # 只读检查用独立连接，避免占用 Session 事务
        conn.execute(text("SET TRANSACTION READ ONLY"))
        existing = conn.execute(text(
            "SELECT system_code, source_code, schema_name, table_name, column_name, code, status "
            "FROM asset.asset_column_value_domains WHERE system_code = :s"),
            {"s": args.source}).mappings().all()
        src_rows = conn.execute(text(
            "SELECT system_code, source_code FROM asset.asset_data_sources WHERE system_code = :s"),
            {"s": args.source}).mappings().all()
    existing_keys = {(e["schema_name"], e["table_name"], e["column_name"], e["code"]) for e in existing}
    existing_confirmed = {(e["schema_name"], e["table_name"], e["column_name"], e["code"])
                          for e in existing if e["status"] == "confirmed"}
    src_code = src_rows[0]["source_code"] if src_rows else None
    if src_code is None:
        print(f"[abort] 平台无 {args.source} 数据源")
        return 2

    plan_rows = []      # 拟插入值域行
    skip = defaultdict(int)
    for entry in data["results"]:
        sch, tab, col = entry["schema"], entry["table"], entry["column"]
        # 键归一：连接器返回行键可能为大写（Oracle 别名折叠 V/C）
        values = [{k.lower(): v for k, v in row.items()} for row in (entry.get("values") or [])]
        # PII 防线（§0.3-5）：任一值命中身份证/手机号，或 2–4 汉字且非字典表列 → 整列作废
        col_pii = any(
            (lambda v: bool(ID18.search(v) or ID15.search(v) or PHONE.search(v)
                            or (not entry.get("is_dict_table") and HAN_2_4.match(v.strip()))))
            ("" if row.get("v") is None else str(row.get("v")))
            for row in values)
        if col_pii:
            skip["pii_suspect_column_discarded"] += len(values)
            continue
        for row in values:
            v = row.get("v")
            v_str = "" if v is None else str(v).strip()
            if not v_str or v_str == "(null)" or v_str.upper() == "NULL":
                skip["null_or_empty"] += 1
                continue
            if ID18.search(v_str) or ID15.search(v_str) or PHONE.search(v_str):
                skip["pii_value"] += 1
                continue
            if len(v_str) > 40 or v_str.startswith(("{", "[")):
                skip["too_long_or_json"] += 1
                continue
            # 硬防线：含义必须有合法字典锚定（dict_source 三段 + dict_table 证据）才可写入，
            # 否则拒绝该含义（回落占位）并计数——防止 r222 式跨字典盲配再次入库
            anchored, meaning, dsrc = is_anchored_meaning(row, bool(entry.get("is_dict_table")))
            if meaning and not anchored:
                skip["unanchored_meaning_rejected"] += 1
                meaning, dsrc = "", ""
            key = (sch, tab, col, v_str)
            if key in existing_keys:
                skip["dup_existing"] += 1
                continue
            if key in existing_confirmed:
                skip["dup_confirmed"] += 1
                continue
            plan_rows.append({
                "system_code": args.source, "source_code": src_code,
                "schema_name": sch, "table_name": tab, "column_name": col,
                "code": v_str,
                "meaning": (meaning or PLACEHOLDER)[:120],
                "domain_kind": "enum",
                "evidence_type": "dict_table" if (dsrc or entry.get("is_dict_table"))
                                 else "live_probe",
                "evidence_detail": {
                    "method": entry.get("method"), "tier": entry.get("tier"),
                    "count": row.get("c") or row.get("n"),
                    "dict_source": dsrc or None,
                    "collected_at": data.get("finished_at"),
                },
            })

    # 汇总
    by_col = defaultdict(int)
    for r in plan_rows:
        by_col[(r["schema_name"], r["table_name"], r["column_name"])] += 1
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source": args.source, "mode": args.mode,
        "collected_results": len(data["results"]),
        "planned_rows": len(plan_rows),
        "planned_columns": len(by_col),
        "skip": dict(skip),
        "by_column": [{"schema": k[0], "table": k[1], "column": k[2], "codes": v}
                      for k, v in sorted(by_col.items())],
    }
    (OUT / f"t3_import_plan_{args.source}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    md = [
        f"# T3 入库预览：{args.source}（mode={args.mode}，{report['generated_at'][:19]}）",
        "",
        f"- 采集结果列 {report['collected_results']}；拟插入 pending 行 **{report['planned_rows']}**（{report['planned_columns']} 列）",
        f"- 跳过：{report['skip']}",
        "",
        "| schema.table.column | 拟插码数 |",
        "|---|---|",
    ]
    md += [f"| {c['schema']}.{c['table']}.{c['column']} | {c['codes']} |" for c in report["by_column"]]
    (OUT / f"t3_import_preview_{args.source}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"[preview] {args.source}: planned={report['planned_rows']} skip={dict(report['skip'])}")

    if args.mode != "apply":
        db.close()
        print("[DONE] dry-run：未写库")
        return 0

    # ---- apply（S3.5，须已备份；每源一个事务）
    inserted = 0
    try:
        now = datetime.now(UTC)
        for r in plan_rows:
            dom = AssetColumnValueDomain(
                system_code=r["system_code"], source_code=r["source_code"],
                schema_name=r["schema_name"], table_name=r["table_name"],
                column_name=r["column_name"], code=r["code"], meaning=r["meaning"],
                note=None, domain_kind="enum", status="pending", conflict_status="none")
            db.add(dom)
            db.flush()
            ev = AssetColumnValueDomainEvidence(
                domain_id=dom.id,
                source_type="dict_table" if r["evidence_type"] == "dict_table" else "live_probe",
                source_system=args.source,
                observed_meaning=(r["meaning"] if r["meaning"] != PLACEHOLDER else None),
                method=json.dumps(r["evidence_detail"], ensure_ascii=False)[:200],
                sample_count=r["evidence_detail"].get("count"),
                observed_at=now, actor=args.operator,
                snippet_ref=None)
            db.add(ev)
            inserted += 1
        db.add(GovernAuditLog(
            module="value_domain", entity_type="vd_batch_import", entity_ref=args.source,
            action="import_pending", before_data=None,
            after_data={"planned": len(plan_rows), "inserted": inserted,
                        "skip": dict(report["skip"]), "mode": "apply", "token": args.confirm_token[:80]},
            operator=args.operator,
            reason="222 T3-S3.5 值域采集入库（pending，待人工确认）"))
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"[abort] 写库失败已回滚：{type(exc).__name__}: {str(exc)[:200]}")
        db.close()
        return 3
    db.close()
    print(f"[DONE] apply：插入 {inserted} 行 pending + 证据 + 审计；请复跑 dry-run 验证插入数为 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())

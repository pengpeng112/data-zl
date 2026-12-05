"""222 T3-S3.4/S3.5 值域安全导入器（容器内执行）。

--mode dry-run（默认）：**只读平台 + 只读采集结果文件，不执行任何 DML**，输出 t3_import_preview.md。
--mode apply --confirm-token <用户批复原文编号>：S3.5 写库（须用户点名批准；写前先按 222 S2.4 方式备份）。

处理规则（222 §4-S3.4）：
  - 剔除 (null)/空值行、高基数列、PII 作废列（collect 已标 skipped，这里再兜底一道值过滤）；
  - 与已有值域撞键（同 system+source+schema+table+column+code，**含 confirmed**）一律跳过；
  - 含义只来自字典对照（dict_meaning / 字典表行），没有就写"实测取值（含义待人工/字典确认）"；
  - 写库（apply）：每源一个事务写 pending + 每值一条 live_probe（业务列）或 dict_table（字典表）证据
    + asset_govern_audit_logs（operator=r222-t3-vd-batch1）→ 复跑 dry-run 插入数为 0。

用法：
  docker exec data-asset-api python /tmp/r222/import_vd_safe.py --source TRANSFUSION_NEW            # dry-run
  docker exec data-asset-api python /tmp/r222/import_vd_safe.py --source TRANSFUSION_NEW \
      --mode apply --confirm-token "批准T3采集2026xxxx"                                              # 获批后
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
)
from sqlalchemy import text

OUT = Path("/tmp/r222/out")
ID18 = re.compile(r"\b\d{6}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
ID15 = re.compile(r"\b\d{6}\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}\b")
PHONE = re.compile(r"1[3-9]\d{9}")
HAN_2_4 = re.compile(r"^[\u4e00-\u9fff]{2,4}$")
PLACEHOLDER = "实测取值（含义待人工/字典确认）"


def main() -> int:
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--mode", choices=["dry-run", "apply"], default="dry-run")
    ap.add_argument("--confirm-token", default="")
    ap.add_argument("--operator", default="r222-t3-vd-batch1", help="审计与证据操作者标识")
    ap.add_argument("--out-dir", default=str(OUT), help="采集输入与预览输出目录（默认 /tmp/r222/out）")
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
            meaning = row.get("dict_meaning") or ""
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
                "evidence_type": "dict_table" if (row.get("dict_source") or entry.get("is_dict_table"))
                                 else "live_probe",
                "evidence_detail": {
                    "method": entry.get("method"), "tier": entry.get("tier"),
                    "count": row.get("c") or row.get("n"),
                    "dict_source": row.get("dict_source"),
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

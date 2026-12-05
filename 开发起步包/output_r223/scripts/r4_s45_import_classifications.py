# -*- coding: utf-8 -*-
"""223-R4 S4.5 分类候选导入（只补缺失对象；label_source='candidate'，绝不覆盖 confirmed/人工）。

输入：/tmp/r224/r4/in/proposals.json（r210 生成器 cand_r1 产物，输入为平台导出的
     source_code/namespace 版表列清单，对象键与库内既有行同口径）
规则：
  - 每条先过平台 sec.validate_labels + sec.resolve_policy(strict=True)（复用现有实现，不自造规则）
  - ref 用 sec.canonical_object_ref（view 归并为 table）
  - 已存在 (object_type, object_ref)（任何 status）一律跳过——只补缺失对象，不做版本升级
  - apply：单事务插入 version=1/status='active'/label_source='candidate'/
    classified_by='r223-r4-classify'/evidence 带 rule_version + 生成器证据 + 审计
--mode dry-run|apply；apply 后复跑 dry-run 应 planned=0。
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.services import dataset_security as sec  # noqa: E402

_ap = argparse.ArgumentParser()
_ap.add_argument("--mode", choices=["dry-run", "apply"], required=True)
_ap.add_argument("--proposals", default="/tmp/r224/r4/in/proposals.json")
_ap.add_argument("--out-dir", default="/tmp/r224/r4/out")
A = _ap.parse_args()
OUT = Path(A.out_dir)
OUT.mkdir(parents=True, exist_ok=True)
OPERATOR = "r223-r4-classify"
RULE_VERSION = "cand_r1"

props = json.load(open(A.proposals, encoding="utf-8"))["proposals"]
db = SessionLocal()
db.execute(text("SET TRANSACTION READ ONLY"))
existing = {(r[0], r[1]) for r in db.execute(text(
    "SELECT object_type, object_ref FROM asset.asset_ds_classifications"))}
id_default = db.execute(text(
    "SELECT column_default FROM information_schema.columns "
    "WHERE table_schema='asset' AND table_name='asset_ds_classifications' AND column_name='id'")).scalar()
db.rollback()

plan, skip = [], Counter()
for p in props:
    ot = p.get("object_type")
    if ot == "view":
        ot = "table"
    if ot not in ("table", "column"):
        skip["unsupported_object_type"] += 1
        continue
    try:
        labels = sec.validate_labels(p.get("labels") or {})
        sec.resolve_policy(labels, strict=True)
        ref = sec.canonical_object_ref(ot, p["physical_key"])
    except Exception:  # noqa: BLE001
        skip["invalid_labels"] += 1
        continue
    if (ot, ref) in existing:
        skip["exists"] += 1
        continue
    plan.append({"object_type": ot, "object_ref": ref, "labels": labels,
                 "protection_level": labels.get("protection_level", "P4"),
                 "object_physical_key": p["physical_key"],
                 "evidence": {"rule_version": RULE_VERSION, "generator_evidence": p.get("evidence")}})

prev = {"proposals": len(props), "planned": len(plan), "skip": dict(skip),
        "planned_by_type": dict(Counter(x["object_type"] for x in plan)),
        "planned_by_level": dict(Counter(x["protection_level"] for x in plan)),
        "existing_rows": len(existing), "id_default": id_default}
print("[%s] %s" % (A.mode, json.dumps(prev, ensure_ascii=False)))
(OUT / "s45_import_preview.json").write_text(json.dumps(prev, ensure_ascii=False, indent=1), encoding="utf-8")
if A.mode == "dry-run":
    sys.exit(0)
if not id_default:
    print("[ABORT] asset_ds_classifications.id 无默认序列，禁止裸插（需平台侧改用 ORM/序列）")
    sys.exit(4)

try:
    n = 0
    for x in plan:
        db.execute(text(
            "INSERT INTO asset.asset_ds_classifications "
            "(object_type, object_ref, labels, protection_level, status, version, prev_version, "
            " classified_by, label_source, classification_schema_version, object_physical_key, evidence) "
            "VALUES (:ot, :ref, cast(:labels AS jsonb), :lvl, 'active', 1, NULL, :by, 'candidate', 'b02_v1', "
            " cast(:pk AS jsonb), cast(:ev AS jsonb))"),
            {"ot": x["object_type"], "ref": x["object_ref"],
             "labels": json.dumps(x["labels"], ensure_ascii=False), "lvl": x["protection_level"],
             "by": OPERATOR, "pk": json.dumps(x["object_physical_key"], ensure_ascii=False),
             "ev": json.dumps(x["evidence"], ensure_ascii=False)})
        n += 1
    db.execute(text(
        "INSERT INTO asset.asset_govern_audit_logs (module, entity_type, entity_ref, action, after_data, operator, reason) "
        "VALUES ('dataset_classification', 'r224_s45_candidates', 'asset_ds_classifications', 'import_missing_candidates', "
        ":after, :op, :reason)"),
        {"after": json.dumps({"imported": n, "planned": len(plan), "skip": dict(skip),
                              "by_type": prev["planned_by_type"], "by_level": prev["planned_by_level"]}, ensure_ascii=False),
         "op": OPERATOR,
         "reason": "223-R4 S4.5 离线候选补缺失对象（label_source=candidate，不覆盖既有行；待工作台人工审）"})
    db.commit()
    print("[apply] DONE inserted=%d" % n)
except Exception as exc:  # noqa: BLE001
    db.rollback()
    print("[ABORT] 已回滚：%s: %s" % (type(exc).__name__, str(exc)[:300]))
    sys.exit(3)

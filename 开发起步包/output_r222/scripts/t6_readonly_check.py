# -*- coding: utf-8 -*-
"""222 T6-S6.4 当前基线只读抽查（容器内执行，只读平台 PG）。

按计划抽 7 系统（HIS、JHEMR_VASTBASE、DATA_CENTER、MOBILE_NURSING、DOCARE、
TRANSFUSION_NEW、MEDICAL_RECORD_MGMT）记录当前态计数，作为终版验收的对照基线。
HIS 身份方案（T2-2B）未定未执行 → 按 system_code='HIS' 精确查的计数即"方案未生效"实证。

输出 /tmp/r222/out/t6_readonly_baseline.json。只 SELECT，不写库，无凭据无患者明细。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/app")
from sqlalchemy import text  # noqa: E402

from app.core.db import engine  # noqa: E402

OUT = Path("/tmp/r222/out")
OUT.mkdir(parents=True, exist_ok=True)
SYSTEMS = ["HIS", "JHEMR_VASTBASE", "DATA_CENTER", "MOBILE_NURSING",
           "DOCARE", "TRANSFUSION_NEW", "MEDICAL_RECORD_MGMT"]
SL = ",".join(f"'{s}'" for s in SYSTEMS)


def q_ro(sql: str, params: dict | None = None):
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        return conn.execute(text(sql), params or {}).mappings().all()


per_system = {}
for s in SYSTEMS:
    per_system[s] = {
        "tables": int(q_ro("SELECT count(*) AS n FROM asset.asset_tables WHERE system_code=:s",
                           {"s": s})[0]["n"]),
        "columns": int(q_ro("SELECT count(*) AS n FROM asset.asset_columns WHERE system_code=:s",
                            {"s": s})[0]["n"]),
        "endpoint_relations": int(q_ro(
            "SELECT count(*) AS n FROM asset.asset_relations "
            "WHERE from_system_code=:s OR to_system_code=:s", {"s": s})[0]["n"]),
        "vd_confirmed": int(q_ro(
            "SELECT count(*) AS n FROM asset.asset_column_value_domains "
            "WHERE system_code=:s AND status='confirmed' AND coalesce(conflict_status,'none')='none'",
            {"s": s})[0]["n"]),
        "vd_pending": int(q_ro(
            "SELECT count(*) AS n FROM asset.asset_column_value_domains "
            "WHERE system_code=:s AND status='pending'", {"s": s})[0]["n"]),
    }

global_counts = {
    "systems_total": int(q_ro("SELECT count(*) AS n FROM asset.asset_systems")[0]["n"]),
    "injectable_vd": int(q_ro(
        "SELECT count(*) AS n FROM asset.asset_column_value_domains "
        "WHERE status='confirmed' AND coalesce(conflict_status,'none')='none'")[0]["n"]),
    "vd_conflicted": int(q_ro(
        "SELECT count(*) AS n FROM asset.asset_column_value_domains "
        "WHERE coalesce(conflict_status,'none')<>'none'")[0]["n"]),
    "vd_pending": int(q_ro(
        "SELECT count(*) AS n FROM asset.asset_column_value_domains WHERE status='pending'")[0]["n"]),
    "relations_total": int(q_ro("SELECT count(*) AS n FROM asset.asset_relations")[0]["n"]),
    "relations_null_endpoint": int(q_ro(
        "SELECT count(*) AS n FROM asset.asset_relations "
        "WHERE from_system_code IS NULL OR to_system_code IS NULL")[0]["n"]),
    "reviews_draft": int(q_ro(
        "SELECT count(*) AS n FROM asset.asset_relation_reviews WHERE review_status='draft'")[0]["n"]),
    "reviews_approved": int(q_ro(
        "SELECT count(*) AS n FROM asset.asset_relation_reviews WHERE review_status='approved'")[0]["n"]),
    "reviews_rejected": int(q_ro(
        "SELECT count(*) AS n FROM asset.asset_relation_reviews WHERE review_status='rejected'")[0]["n"]),
}

out = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "purpose": "T6 当前基线（终版对账对照用；HIS 方案未定未执行，per_system['HIS'] 即方案未生效实证）",
    "per_system": per_system,
    "global_counts": global_counts,
    "expected_after_all_batches": {
        "injectable_vd_formula": "22 + 冲突解锁(0-4) + 用户确认数（取决于你在值域管理页的操作）",
        "parity": "本地三件套行数 = 服务器（需 T2-Phase2B 资产包重导后才可达 0 差异；当前本地多 7 表/343 列）",
    },
}
(OUT / "t6_readonly_baseline.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
print("[out] t6_readonly_baseline.json")
print(json.dumps(global_counts, ensure_ascii=False))

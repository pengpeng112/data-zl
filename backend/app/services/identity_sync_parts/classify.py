# -*- coding: utf-8 -*-
"""identity_sync_parts.classify：科室/角色映射、变更统计与阈值闸（215 Day5 拆分）。

实现自 identity_sync_orchestrator 机械抽取（方法体零改动）；门面全量重导出。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.identity import IdentityPerson, IdentityPersonDepartment
from ...models.identity_sync import (
    IdentitySyncWatermark,
    IdentityRoleMapping,
    IdentityManagedRelation,
)
from ...services.identity_classification import allowed_additional_group_classes
from ...services.identity_hmac import (
    compute_account_fingerprint,
    compute_action_hash,
)
from ...services.identity_time import (
    as_aware as _as_aware,
)

from .foundation import _now, _strip_sensitive

logger = logging.getLogger(__name__)



SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"


def _get_person_depts(db: Session, person_code: str, classification: str | None = None) -> tuple[str | None, list[str]]:
    """Return (primary_dept, additional_depts) for a person.

    - Primary dept: the is_primary=True relation (HIS STAFF_DICT /
      SYS_EMPLOYEE source), deterministic — never set-order dependent.
    - Additional depts: only staff-group relations whose GROUP_CLASS is in
      the per-classification whitelist (plan 107 §5.4 mapped to live values:
      doctor -> 病区医生, nurse -> 病区护士, pharmacist -> none).
    - Pharmacists get the primary dept only (plan 107 §0.3.1).
    """
    rows = db.scalars(
        select(IdentityPersonDepartment).where(
            IdentityPersonDepartment.person_code == person_code,
        )
    ).all()

    person = db.scalar(select(IdentityPerson).where(IdentityPerson.person_code == person_code))
    primary = person.dept_code if person and person.dept_code else None
    if not primary:
        primaries = sorted(
            (r for r in rows if r.is_primary and r.dept_code),
            key=lambda r: (0 if r.source_table == "FXHIS.SYS_EMPLOYEE" else 1, r.dept_code),
        )
        primary = primaries[0].dept_code if primaries else None

    allowed = allowed_additional_group_classes(classification or "")
    additionals: list[str] = []
    seen: set[str] = set()
    for row in sorted(rows, key=lambda r: (r.dept_code or "")):
        if row.is_primary or not row.dept_code or row.dept_code == primary:
            continue
        # 附加科室只来自人员组白名单（107 §5.4）；DOCTOR_GROUP 等非组来源不产生附加科室
        if row.source_table != STAFF_GROUP_SOURCE_TABLE:
            continue
        if not row.group_class or row.group_class not in allowed:
            continue
        if row.dept_code not in seen:
            seen.add(row.dept_code)
            additionals.append(row.dept_code)
    return primary, additionals

def _get_role_mapping(db: Session, target_system: str, classification: str) -> dict | None:
    row = db.scalar(
        select(IdentityRoleMapping).where(
            IdentityRoleMapping.target_system == target_system,
            IdentityRoleMapping.person_classification == classification,
            IdentityRoleMapping.is_active.is_(True),
        )
    )
    if not row:
        return None
    return {"role_code": row.role_code, "role_name_cn": row.role_name_cn, "extra_config": row.extra_config or {}}

def _compute_change_stats(
    db: Session,
    candidates: list[dict],
    *,
    jhemr_existing: set[str] | None = None,
) -> dict[str, Any]:
    """Compute real new/update/deactivate composition and watermark freshness.

    - new: candidate without an active managed relation in BOTH targets AND
      absent from JHEMR（真实新建号；jhemr_existing=None 时退回旧口径）
    - align_existing: W10 方案 C——JHEMR 账号已存在的首次纳管（additive align，
      补角色组/科室/登录方式），不计入 max_new 与 max_change_ratio，受
      identity_cb_max_align 单独约束
    - update: managed candidate with a real change signal — HIS
      MODIFIEDTIME increment touched the person（真正的字段变更），
      or the JHEMR existence check failed（fail-closed 保守回退旧口径）
    - resync_unchanged: 176 F-2——托管在册且不在 HIS 增量内的例行 resync
      （空增量夜的全托管圈约 110 人），单列计数，不计入 max_update 与
      max_change_ratio（比照 W10 对 align_existing 的处理）。仍受
      max_candidates 总量约束；JHEMR 存在性检查失败时不享受该豁免。
    - deactivate: managed persons no longer eligible (status/classification change)
    - watermark_gap_hours: hours since the last successful HIS collection
    - scope: all eligible active persons (denominator for change ratio)
    """
    managed_fps: set[str] = set()
    rows = db.scalars(
        select(IdentityManagedRelation.account_fingerprint).where(
            IdentityManagedRelation.status == "active",
        )
    ).all()
    managed_fps = {r for r in rows if r}

    new_count = 0
    update_count = 0
    align_existing_count = 0
    resync_unchanged_count = 0
    for c in candidates:
        fp_cdms = compute_account_fingerprint(c["emp_no"], "CDMS", settings.identity_hmac_key_ref)
        fp_jhemr = compute_account_fingerprint(c["emp_no"], "JHEMR", settings.identity_hmac_key_ref)
        if fp_cdms in managed_fps or fp_jhemr in managed_fps:
            if jhemr_existing is not None and not c.get("modified_time"):
                resync_unchanged_count += 1
            else:
                update_count += 1
        elif jhemr_existing is not None and c["emp_no"] in jhemr_existing:
            align_existing_count += 1
        else:
            new_count += 1

    scope = db.scalar(
        select(func.count()).select_from(IdentityPerson).where(
            IdentityPerson.source_create_date >= MANAGED_SINCE,
            IdentityPerson.employment_status == "active",
            IdentityPerson.classification.in_(list(ELIGIBLE_CLASSIFICATIONS)),
        )
    ) or 0

    deactivate_count = 0
    if managed_fps:
        eligible_codes = {c["emp_no"] for c in candidates}
        seen_codes: set[str] = set()
        all_persons = db.scalars(
            select(IdentityPerson).where(IdentityPerson.classification.in_(list(ELIGIBLE_CLASSIFICATIONS)))
        ).all()
        for person in all_persons:
            if not person.person_code or person.person_code in seen_codes:
                continue
            seen_codes.add(person.person_code)
            if person.person_code in eligible_codes:
                continue
            fp = compute_account_fingerprint(person.person_code, "CDMS", settings.identity_hmac_key_ref)
            fp_j = compute_account_fingerprint(person.person_code, "JHEMR", settings.identity_hmac_key_ref)
            if fp in managed_fps or fp_j in managed_fps:
                deactivate_count += 1

    watermark_gap_hours = 0.0
    wm = db.scalar(
        select(IdentitySyncWatermark).order_by(IdentitySyncWatermark.last_run_at.desc())
    )
    if wm is not None and wm.last_run_at is not None:
        last_run = _as_aware(wm.last_run_at)
        watermark_gap_hours = max(0.0, (_now() - last_run).total_seconds() / 3600.0)

    return {
        "new": new_count,
        "update": update_count,
        "align_existing": align_existing_count,
        "resync_unchanged": resync_unchanged_count,
        "deactivate": deactivate_count,
        "scope": max(int(scope), 1),
        "watermark_gap_hours": round(watermark_gap_hours, 2),
        # 行数守恒需要源端实时行数，编排器不直连 HIS；采集阶段负责记录，
        # 此处保留 0 并在报告中标注未接线（见 110 号复核报告 R-统计）。
        "source_row_delta_pct": 0,
    }

def check_thresholds(candidates: list[dict], stats: dict[str, int]) -> dict[str, Any]:
    """Check circuit breaker thresholds. Returns triggered dimension or None."""
    total = len(candidates)
    if total > settings.identity_cb_max_candidates:
        return {"triggered": True, "dimension": "max_candidates", "value": total, "limit": settings.identity_cb_max_candidates}
    if stats.get("new", 0) > settings.identity_cb_max_new:
        return {"triggered": True, "dimension": "max_new", "value": stats["new"], "limit": settings.identity_cb_max_new}
    # 176 F-2：update 只含真实变更（HIS 增量命中）或存在性检查失败的保守回退；
    # 托管在册例行 resync 在 stats["resync_unchanged"] 单列，不计入本维度与
    # 下方 change_ratio（比照 align_existing 的豁免方式），仍受 max_candidates 约束。
    if stats.get("update", 0) > settings.identity_cb_max_update:
        return {"triggered": True, "dimension": "max_update", "value": stats["update"], "limit": settings.identity_cb_max_update}
    # W10 方案 C：现存用户对齐单独设上限（防群体性误对齐），不计入 max_new/ratio
    if stats.get("align_existing", 0) > settings.identity_cb_max_align:
        return {"triggered": True, "dimension": "max_align", "value": stats["align_existing"], "limit": settings.identity_cb_max_align}
    if stats.get("deactivate", 0) > settings.identity_cb_max_deactivate:
        return {"triggered": True, "dimension": "max_deactivate", "value": stats["deactivate"], "limit": settings.identity_cb_max_deactivate}
    scope = max(int(stats.get("scope", total)), 1)
    change_ratio = (stats.get("new", 0) + stats.get("update", 0) + stats.get("deactivate", 0)) / scope
    if change_ratio > settings.identity_cb_max_change_ratio:
        return {"triggered": True, "dimension": "max_change_ratio", "value": round(change_ratio, 3), "limit": settings.identity_cb_max_change_ratio}
    # Watermark continuity check (plan 107 section 3)
    wm_limit = settings.identity_cb_max_watermark_gap_hours
    if stats.get("watermark_gap_hours", 0) > wm_limit:
        return {"triggered": True, "dimension": "watermark_continuity", "value": stats["watermark_gap_hours"], "limit": wm_limit}
    # Source row count conservation (plan 107 section 3)
    if stats.get("source_row_delta_pct", 0) > 20:
        return {"triggered": True, "dimension": "source_row_conservation", "value": stats["source_row_delta_pct"], "limit": 20}
    return {"triggered": False}

def _display_name(db: Session, emp_no: str) -> str:
    """Real display name for business-DB writes (never masked emp_no).

    Masking is for logs/audit/API output only; writing a masked value
    (e.g. "12****34") into CDMS/JHEMR display-name columns would corrupt
    production data. Resolves the canonical IdentityPerson.person_name_cn.
    """
    person = db.scalar(select(IdentityPerson).where(IdentityPerson.person_code == emp_no))
    name = person.person_name_cn.strip() if person and person.person_name_cn else ""
    if not name:
        # No real name available: fail closed rather than write a masked value.
        raise RuntimeError("display_name_unavailable; refusing to write masked value")
    return name

def _register_managed(
    db: Session,
    *,
    batch_id: str,
    target_system: str,
    fingerprint: str,
    emp_no: str,
    classification: str,
    dept_codes: list[str],
    role_code: str | None,
    target_table: str,
    action: str,
    idem_key: str,
    status: str,
) -> IdentityManagedRelation:
    """Upsert an IdentityManagedRelation keyed by idempotency_key.

    Used on retries: when a previous failed/gated attempt left a
    pending_reconcile row, re-applying must UPDATE that row (the unique
    constraint on idempotency_key rejects a plain insert) and must NOT
    short-circuit as idempotent_skip.
    """
    existing = db.scalar(
        select(IdentityManagedRelation).where(IdentityManagedRelation.idempotency_key == idem_key)
    )
    data = _strip_sensitive(
        {"classification": classification, "dept_count": len(dept_codes)}
        | ({"role_group": role_code} if role_code else {})
    )
    if existing is not None:
        existing.batch_id = batch_id
        existing.status = status
        existing.account_fingerprint = fingerprint
        existing.relation_data = data
        db.flush()
        return existing
    row = IdentityManagedRelation(
        batch_id=batch_id,
        target_system=target_system,
        account_fingerprint=fingerprint,
        composite_business_key=(
            f"CDMS:FLOGINNAME:fingerprint={fingerprint}" if target_system == "CDMS"
            else f"JHEMR:db_user+hospital_no:fingerprint={fingerprint}"
        ),
        emp_no_masked=None,
        relation_type="account",
        target_table=target_table,
        target_key=fingerprint,
        relation_data=data,
        template_version=TEMPLATE_VERSION,
        action_hash=compute_action_hash(fingerprint, target_system, action, target_table, TEMPLATE_VERSION),
        status=status,
        idempotency_key=idem_key,
    )
    db.add(row)
    db.flush()
    return row

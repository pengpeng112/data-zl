# -*- coding: utf-8 -*-
"""清单版本快照（不可变；lazy 创建，不伪造历史版本）。

215 Day5 拆分自 quality_execution_service。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.quality_governance import (
    QualityControl,
    QualityControlDetector,
    QualityControlRevision,
)
from .constants import WORKER_ACTOR

_CONTROL_SNAPSHOT_FIELDS = (
    "title", "description", "dimension", "category", "primary_system_code",
    "related_system_codes", "object_key", "object_name_snapshot", "metric_name",
    "metric_unit", "comparator", "threshold_value", "no_data_policy",
    "default_severity", "default_priority", "default_dept_code", "default_person_code",
    "schedule_expr", "timezone", "verification_policy", "required_pass_count",
    "source_code", "freshness_hours", "recheck_policy", "sla_hours", "execution_plan",
)


def _jsonable(value: Any) -> Any:
    """快照值转 JSON 安全类型（Decimal→float、datetime→iso、其余原样）。"""
    from decimal import Decimal

    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def ensure_revision(
    db: Session, control: QualityControl, *, actor: str = WORKER_ACTOR, origin: str = "current",
) -> QualityControlRevision:
    rev = db.scalar(
        select(QualityControlRevision).where(
            QualityControlRevision.control_id == control.id,
            QualityControlRevision.version == (control.version or 1),
        )
    )
    if rev is not None:
        return rev
    detectors = db.scalars(
        select(QualityControlDetector).where(QualityControlDetector.control_id == control.id)
    ).all()
    definition = _jsonable({f: getattr(control, f) for f in _CONTROL_SNAPSHOT_FIELDS})
    definition["version"] = control.version or 1
    def _det_snap(d: QualityControlDetector) -> dict[str, Any]:
        snap = {
            "detector_id": d.id, "detector_kind": d.detector_kind, "detector_ref": d.detector_ref,
            "detector_version": d.detector_version, "status": d.status,
        }
        if d.detector_kind == "value_domain" and isinstance(d.result_mapping, dict):
            # T08：修订快照携带值域绑定身份（码集指纹按运行观测冻结，见 threshold_snapshot）
            snap["value_domain_binding"] = {
                f: d.result_mapping.get(f) for f in
                ("system_code", "source_code", "schema_name", "table_name", "column_name")
            }
        return snap

    definition["detectors"] = [_det_snap(d) for d in detectors]
    rev = QualityControlRevision(
        control_id=control.id,
        version=control.version or 1,
        definition_snapshot=definition,
        scope_json=None,
        source_code=control.source_code,
        object_key=control.object_key,
        detector_versions=definition["detectors"],
        origin=origin,
        created_by=actor,
    )
    db.add(rev)
    db.flush()
    return rev

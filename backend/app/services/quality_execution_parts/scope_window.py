# -*- coding: utf-8 -*-
"""稳定范围键与执行窗口门禁（215 Day5 拆分自 quality_execution_service）。

- 稳定范围键（207 §4.2：规范化范围结构生成摘要，不再截断标题充当键）
- 执行窗口门禁（allowed_hours 解析与到窗判断）
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from ...core.config import settings
from ...models.quality_governance import QualityControl, QualityControlDetector


def compute_scope_key(parts: dict[str, Any]) -> str:
    canonical = json.dumps(
        {k: ("" if parts.get(k) is None else str(parts.get(k))) for k in sorted(parts)},
        ensure_ascii=False, separators=(",", ":"), sort_keys=True,
    )
    return "sk:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:40]


def control_scope_parts(control: QualityControl, detector: QualityControlDetector | None) -> dict[str, Any]:
    """稳定对象键：system + source + object_key + 检测器目标。展示名不参与身份。"""
    mapping = (detector.scope_mapping if detector is not None else None) or {}
    return {
        "system_code": control.primary_system_code or "",
        "source_code": (control.source_code or mapping.get("source_code") or ""),
        "object_key": control.object_key or mapping.get("object_key") or "",
        "detector_kind": detector.detector_kind if detector is not None else "",
        "detector_ref": detector.detector_ref if detector is not None else "",
        "granularity": mapping.get("granularity") or "table",
    }


def parse_allowed_hours(spec: str) -> set[int] | None:
    """'0-6,22' → {0..6,22}；空/None → None（不限）。"""
    spec = (spec or "").strip()
    if not spec:
        return None
    hours: set[int] = set()
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            lo, hi = chunk.split("-", 1)
            hours.update(range(int(lo), int(hi) + 1))
        else:
            hours.add(int(chunk))
    return hours or None


def _control_allowed_hours(control: QualityControl) -> set[int] | None:
    plan = control.execution_plan if isinstance(control.execution_plan, dict) else {}
    spec = plan.get("allowed_hours") or settings.quality_execution_allowed_hours
    return parse_allowed_hours(spec)


def now_in_window(control: QualityControl, now: datetime) -> bool:
    hours = _control_allowed_hours(control)
    if hours is None:
        return True
    return now.hour in hours


def next_window_at(control: QualityControl, now: datetime) -> datetime | None:
    hours = _control_allowed_hours(control)
    if hours is None:
        return None
    for offset in range(1, 26):
        candidate = (now + timedelta(hours=offset)).replace(minute=0, second=0, microsecond=0)
        if candidate.hour in hours:
            return candidate
    return None

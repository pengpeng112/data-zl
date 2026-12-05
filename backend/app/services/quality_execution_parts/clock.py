# -*- coding: utf-8 -*-
"""quality_execution_parts 统一时钟（215 Day5 拆分自 quality_execution_service）。"""

from __future__ import annotations

from datetime import datetime, timezone


def _now() -> datetime:
    return datetime.now(timezone.utc)

# -*- coding: utf-8 -*-
"""JHEMR 身份适配器纯助手（215 Day5 拆分自 jhemr_identity_adapter）。

脱敏/规范化/凭据解析均为纯计算或文件读取，不连任何数据库。
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

try:  # reuse the platform credential_ref resolver when running inside the app
    from ..credentials import resolve as _resolve_credential_ref
except Exception:  # pragma: no cover - standalone use without the app package
    _resolve_credential_ref = None

from .errors import JhemrIdentityError


def _way_csv(ways: set[str]) -> str:
    def _key(item: str) -> tuple:
        return (0, int(item)) if item.isdigit() else (1, item)

    return ",".join(sorted((str(w) for w in ways if w), key=_key))


def _resolve_credentials(credential_ref: str) -> tuple[str, str]:
    """Resolve ``credential_ref`` to ``(username, password)``.

    Accepts ``file://<path>``, ``env:<VAR>`` (via the platform resolver) or a
    bare filesystem path. The file format is a single ``username:password``
    line. Contents are never logged.
    """
    user: str | None = None
    password: str | None = None
    if _resolve_credential_ref is not None:
        user, password = _resolve_credential_ref(credential_ref)
    if not user or not password:
        raw_ref = (credential_ref or "").strip()
        path_str = raw_ref[7:] if raw_ref.startswith("file://") else raw_ref
        try:
            content = Path(path_str).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise JhemrIdentityError(
                f"cannot read JHEMR write credential file for ref '{raw_ref}': "
                f"{type(exc).__name__}"
            ) from exc
        if ":" in content:
            user, password = content.split(":", 1)
    if not user or not password:
        raise JhemrIdentityError(
            "JHEMR write credential could not be resolved "
            "(expected 'username:password')"
        )
    return user, password


def _mask(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    if not text:
        return None
    if len(text) <= 4:
        return "*" * len(text)
    return f"{text[:2]}{'*' * (len(text) - 4)}{text[-2:]}"


def _normalize_raw_time(value: Any) -> str | None:
    """186 v1.10 §13.3：目标侧时间原始值规范化（仅变更检测用）。

    datetime → isoformat() 字符串；str → strip()；None → None；其余类型 →
    str()。不做任何时区换算、不做任何容差——时间一致不是锁所有权证明，
    只是“本规则停用后目标行未被再次修改”的变更检测输入。
    """
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, str):
        return value.strip()
    return str(value)

"""Shared status, exit-code and redaction rules for identity sync (plan 122).

This module is deliberately side-effect free so the runner and isolated tests
use exactly the same aggregation rules.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import Any, Mapping

SYNC_STATUSES = frozenset({
    "success", "partial_success", "failed", "skipped", "running",
    "overdue", "misconfigured",
})
SUBTASK_CODES = (
    "main_account_sync",
    "jhemr_signature_sync",
    "jhemr_education_title_sync",
    "jhemr_user_dept_sync",
    "cdms_user_dept_sync",
    "jhemr_login_sign_sync",
)
EXIT_CODES = {
    "success": 0,
    "skipped": 0,
    "running": 0,
    "partial_success": 2,
    "failed": 1,
    "misconfigured": 1,
    "overdue": 1,
}

_SENSITIVE_WORDS = re.compile(
    r"(?i)(password|passwd|token|secret|signature_(?:image|content|data)|sql|param|employee|emp_no|name|phone|id_no)"
)


def normalize_status(value: Any, *, default: str = "failed") -> str:
    status = str(value or "").strip().lower()
    # Legacy statuses are normalized at the boundary and never exposed by the
    # new status API.  "partial" is the orchestrator's P0-6/§13.5 soft state
    # (source incomplete / truncated / target_missing / blocked): it means the
    # main task did its work, so it must not fall through to the "failed"
    # default and fail-close every downstream subtask (189 修复）.
    aliases = {"circuit_open": "failed", "threshold_exceeded": "failed", "lock_held": "skipped", "partial": "partial_success"}
    status = aliases.get(status, status)
    return status if status in SYNC_STATUSES else default


def aggregate_overall_status(
    main_status: Any,
    signature_status: Any,
    *,
    signature_required: bool = True,
    lock_reason: str | None = None,
    title_status: Any = "success",
    title_required: bool = True,
    dept_status: Any = "success",
    dept_required: bool = True,
    cdms_dept_status: Any = "success",
    cdms_dept_required: bool = False,
    login_sign_status: Any = "success",
    login_sign_required: bool = True,
) -> str:
    """Aggregate all required durable subtasks without hiding failures."""
    main = normalize_status(main_status)
    signature = normalize_status(signature_status)
    title = normalize_status(title_status)
    dept = normalize_status(dept_status)
    cdms_dept = normalize_status(cdms_dept_status)
    login_sign = normalize_status(login_sign_status)
    # 189 修复：主任务 partial（软状态）与 success 同为"已完成主干"；
    # 子任务照常参与汇总，整体最多记 partial_success，不再落 failed。
    main_soft = main in {"success", "partial_success"}
    if lock_reason == "lock_held" or main == "skipped":
        return "skipped"
    if main in {"failed", "misconfigured", "overdue"}:
        return main
    if (
        main == "running"
        or signature == "running"
        or title == "running"
        or dept == "running"
        or (cdms_dept_required and cdms_dept == "running")
        or login_sign == "running"
    ):
        return "running"
    if signature_required and signature in {"failed", "misconfigured", "overdue"}:
        return "partial_success" if main_soft else signature
    if title_required and title in {"failed", "misconfigured", "overdue"}:
        return "partial_success" if main_soft else title
    if dept_required and dept in {"failed", "misconfigured", "overdue"}:
        return "partial_success" if main_soft else dept
    if cdms_dept_required and cdms_dept in {"failed", "misconfigured", "overdue"}:
        return "partial_success" if main_soft else cdms_dept
    if login_sign_required and login_sign in {"failed", "misconfigured", "overdue"}:
        return "partial_success" if main_soft else login_sign
    all_done_ok = (
        (not signature_required or signature in {"success", "skipped"})
        and (not title_required or title in {"success", "skipped"})
        and (not dept_required or dept in {"success", "skipped"})
        and (not cdms_dept_required or cdms_dept in {"success", "skipped"})
        and (not login_sign_required or login_sign in {"success", "skipped"})
    )
    if main == "success" and all_done_ok:
        return "success"
    if main == "partial_success" and all_done_ok:
        return "partial_success"
    if main == "skipped" and signature in {"skipped", "success"}:
        return "skipped"
    return "partial_success" if main_soft else "failed"


def runner_exit_code(status: Any) -> int:
    return EXIT_CODES.get(normalize_status(status), 1)


def short_fingerprint(value: str | None) -> str | None:
    """Return at most 12 chars for stdout/logs; storage keeps full HMAC."""
    if not value:
        return None
    return str(value)[:12]


def error_code_masked(exc: BaseException | str | None) -> str:
    """Keep only a stable, non-sensitive exception class/code token."""
    if exc is None:
        return "unknown"
    if isinstance(exc, BaseException):
        name = type(exc).__name__
    else:
        match_name = re.match(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", str(exc).strip())
        name = match_name.group(0) if match_name else "UnknownError"
    # Preserve common database error numbers without messages or SQL text.
    text = str(exc)
    if re.search(r"(?i)(password|passwd|token|secret|signature|sql|param|employee|emp_no|name|phone|id_no)", text):
        return "SensitiveError"
    match = re.search(r"(?:SQLSTATE|ORA-|error code|code)\s*[:=]?\s*([A-Z0-9_-]{3,16})", text, re.I)
    suffix = match.group(1).upper() if match else ""
    return f"{name}:{suffix}"[:64] if suffix else name[:64]


def increment_error(errors: dict[str, dict[str, int]], category: str, exc: BaseException | str | None) -> None:
    code = error_code_masked(exc)
    bucket = errors.setdefault(category, {})
    bucket[code] = int(bucket.get(code, 0)) + 1


def redacted_summary(data: Mapping[str, Any] | None) -> dict[str, Any]:
    """Recursively remove sensitive keys and cap list output for reports."""
    if not data:
        return {}
    output: dict[str, Any] = {}
    for key, value in data.items():
        if _SENSITIVE_WORDS.search(str(key)):
            continue
        if re.search(r"(?i)(error_message|^error$|exception)", str(key)):
            output["error_code_masked"] = error_code_masked(value)
            continue
        if isinstance(value, Mapping):
            output[str(key)] = redacted_summary(value)
        elif isinstance(value, (list, tuple)):
            output[str(key)] = [redacted_summary(v) if isinstance(v, Mapping) else v for v in value[:3]]
        else:
            output[str(key)] = value
    return output


def config_fingerprint(provider: str, cron: str, timezone: str, enabled: bool) -> str:
    raw = f"{provider}|{cron}|{timezone}|{bool(enabled)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def tie_breaker_after(create_date: Any, employee_key: str | None, candidate_date: Any, candidate_key: str | None) -> bool:
    """Composite timestamp + stable employee key ordering for watermarks."""
    if candidate_date is None:
        return False
    if create_date is None:
        return True
    if create_date > candidate_date:
        return True
    if create_date < candidate_date:
        return False
    return str(employee_key or "") > str(candidate_key or "")


def summarize_counts(statuses: list[str]) -> dict[str, int]:
    counts = Counter(normalize_status(s) for s in statuses)
    return {key: int(counts.get(key, 0)) for key in ("success", "partial_success", "failed", "skipped", "running", "overdue", "misconfigured")}


def stdout_summary(*, overall_status: str, run_id: str | None, main: Mapping[str, Any], signature: Mapping[str, Any], title: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Strict one-shot stdout contract: no free-form report or identifiers."""
    title = title or {}
    error_classes: dict[str, Any] = {}
    for source_errors in (main.get("error_classes") or {}, signature.get("error_classes") or {}, title.get("error_classes") or {}):
        for category, values in source_errors.items():
            if isinstance(values, Mapping):
                bucket = error_classes.setdefault(category, {})
                for code, count in values.items():
                    bucket[code] = int(bucket.get(code, 0)) + int(count or 0)
            else:
                error_classes[category] = values
    return {
        "status": normalize_status(overall_status),
        "run_id": run_id,
        "counts": {
            "main_planned": int(main.get("candidates") or main.get("candidates_total") or 0),
            "main_success": int(main.get("success_count") or main.get("success") or 0),
            "main_failed": int(main.get("failed_count") or main.get("failed") or 0),
            "main_skipped": int(main.get("skipped_count") or main.get("skipped") or 0),
            "signature_planned": int(signature.get("planned_count") or signature.get("source_signatures") or 0),
            "signature_inserted": int(signature.get("inserted") or 0),
            "signature_failed": int(signature.get("failed") or 0),
            "signature_skipped": int(signature.get("skipped_existing") or 0) + int(signature.get("skipped_no_user") or 0),
            "title_planned": int(title.get("planned_count") or 0),
            "title_updated": int(title.get("updated") or 0),
            "title_failed": int(title.get("failed") or 0),
            "title_skipped": int(title.get("skipped_equal") or 0) + int(title.get("skipped_no_user") or 0),
            "title_target_committed_pending_audit": int(title.get("target_committed_pending_audit") or 0),
        },
        "error_classes": error_classes,
        "failed_fingerprints": list((title.get("failed_fingerprints") or signature.get("failed_fingerprints") or []))[:3],
    }

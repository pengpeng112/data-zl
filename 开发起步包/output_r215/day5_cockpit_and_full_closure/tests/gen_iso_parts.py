# -*- coding: utf-8 -*-
"""D5 机械抽取：identity_sync_orchestrator.py → identity_sync_parts/*（按函数名 AST 定位）。"""
import ast, io, os

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
SRC = os.path.join(REPO, "backend", "app", "services", "identity_sync_orchestrator.py")
DST = os.path.join(REPO, "backend", "app", "services", "identity_sync_parts")
os.makedirs(DST, exist_ok=True)

lines = io.open(SRC, encoding="utf-8-sig").read().splitlines()
tree = ast.parse("\n".join(lines))

# 顶层函数名 -> (start_line, end_line)
funcs = {}
for node in tree.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        funcs[node.name] = (node.lineno, node.end_lineno)

def block(a, b):
    return "\n".join(lines[a - 1:b])

def blocks(names):
    return "\n\n".join(block(*funcs[n]) for n in names)

COMMON_IMPORTS = '''from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from ...core.config import settings
from ...models.identity import IdentityPerson, IdentityPersonDepartment, IdentityPersonSource
from ...models.identity_sync import (
    IdentitySyncBatch,
    IdentitySyncAction,
    IdentitySyncWatermark,
    IdentityRoleMapping,
    IdentityProtectedAccount,
    IdentityManagedRelation,
    IdentitySyncCompensation,
    IdentityClassificationRecord,
    IdentityDistributedLock,
    IdentitySchedulerRun,
    IdentityCircuitBreaker,
    IdentityAccountStateDecision,
    IdentityAccountStateAttempt,
)
from ...services.identity_classification import allowed_additional_group_classes
from ...services.identity_hmac import (
    compute_account_fingerprint,
    compute_action_hash,
    compute_idempotency_key,
    compute_batch_fingerprint,
)
from ...services.identity_watermark import advance_watermark, get_watermark, max_watermark, window_start
from ...services.identity_sync_audit import _person_trace
from ...services.identity_sync_status import error_code_masked, short_fingerprint
from ...services.identity_time import (
    as_aware as _as_aware,
    is_after_modified_watermark as _is_after_modified_watermark,
)
from ...services.identity_sync_action_gate import (
    current_run_mode,
    approved_disable_persons,
    dispatch_identity_state_action,
    get_or_open_window,
    mark_reservation,
    person_is_protected,
    protection_mapping_report,
    reserve_window_slot,
    window_reservation_status,
    IdentityWindowBudget,
)

logger = logging.getLogger(__name__)
'''

CONSTANTS = '''SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"
'''

FILES = {
    "foundation.py": ("锁/熔断器/脱敏/哈希基础件（215 Day5 拆分自 identity_sync_orchestrator）。", [
        "_now", "_now_shanghai", "_mask_emp_no", "_strip_sensitive", "_action_hash",
        "acquire_lock", "release_lock", "check_circuit_breaker", "record_success", "record_failure",
    ]),
    "candidates.py": ("夜间/停用/账号状态候选采集与分类（215 Day5 拆分自 identity_sync_orchestrator）。", [
        "_modified_employee_times", "select_nightly_candidates", "select_deactivate_candidates",
        "_latest_decisions_by_person", "_protected_target_accounts", "_person_is_protected",
        "_account_state_actions_enabled", "_latest_attempt", "_missing_retry_targets",
        "select_account_state_actions",
    ]),
    "account_state.py": ("账号状态动作处理（决策/尝试留证/证据）215 Day5 拆分。", [
        "_record_state_attempt", "_latest_executed_disable_at", "_origin_disable_evidence",
        "_process_account_state_person",
    ]),
    "classify.py": ("科室/角色映射、变更统计与阈值闸（215 Day5 拆分）。", [
        "_get_person_depts", "_get_role_mapping", "_compute_change_stats", "check_thresholds",
        "_display_name", "_register_managed",
    ]),
    "candidate_actions.py": ("候选个体执行/停用执行/验证批/写门禁（215 Day5 拆分）。"
        "\n\n被门面 patch 靶点（_apply_cdms_target/_apply_jhemr_target/_readback_*/"
        "_fetch_jhemr_existing_emp_nos）在本文件内一律经函数内延迟导入"
        "（``from ..identity_sync_orchestrator import X``）调用：调用时解析门面"
        "命名空间，测试对门面的字符串 patch 对新调用链生效。", [
        "_process_deactivate_candidate", "_process_single_candidate", "_check_hmac_key_nonempty",
        "check_write_gates", "run_validation_batch", "run_gate_checks",
    ]),
}

HEADER = '''# -*- coding: utf-8 -*-
"""identity_sync_parts.{name}：{doc}

实现自 identity_sync_orchestrator 机械抽取（方法体零改动）；门面全量重导出。
"""

{imports}

{constants}

'''

for fname, (doc, names) in FILES.items():
    text = HEADER.format(name=fname.replace(".py", ""), doc=doc,
                         imports=COMMON_IMPORTS, constants=CONSTANTS) + blocks(names) + "\n"
    with io.open(os.path.join(DST, fname), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(fname, len(text.splitlines()), "lines")

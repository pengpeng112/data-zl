# -*- coding: utf-8 -*-
"""D5 门面重写：identity_sync_orchestrator.py 保留 patch 靶点+pipeline 编排+重导出 parts。"""
import ast, io, os

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
SRC = os.path.join(REPO, "backend", "app", "services", "identity_sync_orchestrator.py")

lines = io.open(SRC, encoding="utf-8-sig").read().splitlines()
tree = ast.parse("\n".join(lines))
funcs = {n.name: (n.lineno, n.end_lineno) for n in tree.body
         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

def block(a, b):
    return "\n".join(lines[a - 1:b])

HEADER = '''"""Identity sync orchestrator: full auto pipeline per plan 107.

Pipeline: collect -> preflight -> plan -> apply -> readback -> reconcile -> report.
Two independent targets (CDMS, JHEMR) with independent transactions.
No human approval for normal nightly batches. No confirmation token.
HMAC account fingerprint binding. Circuit breaker. Idempotent.

215 Day5 拆分说明：
  实现移至 identity_sync_parts/*（foundation/candidates/account_state/classify/
  candidate_actions）。本文件保留：①全部字符串 patch 靶点函数
  （_fetch_jhemr_existing_emp_nos/_apply_cdms_target/_apply_jhemr_target/
  _readback_cdms_target/_readback_jhemr_target）——测试
  ``patch("app.services.identity_sync_orchestrator.X")`` 必须命中本模块命名空间；
  ②关键编排 run_nightly_pipeline；③旧命名空间全量兼容重导出（同一对象身份）。
  parts 内对 patch 靶点的调用经函数内延迟导入本模块，patch 对新调用链生效。
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from ..core.config import settings  # noqa: F401  # patch 靶点（共享对象）
from ..models.identity import IdentityPerson, IdentityPersonDepartment, IdentityPersonSource  # noqa: F401
from ..models.identity_sync import (  # noqa: F401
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
from ..services.identity_classification import allowed_additional_group_classes  # noqa: F401
from ..services.identity_hmac import (  # noqa: F401
    compute_account_fingerprint,
    compute_action_hash,
    compute_idempotency_key,
    compute_batch_fingerprint,
)
from ..services.identity_watermark import advance_watermark, get_watermark, max_watermark, window_start  # noqa: F401
from ..services.identity_sync_audit import _person_trace  # noqa: F401
from ..services.identity_sync_status import error_code_masked, short_fingerprint  # noqa: F401
from ..services.identity_time import (  # noqa: F401
    as_aware as _as_aware,
    is_after_modified_watermark as _is_after_modified_watermark,
)
from ..services.identity_sync_action_gate import (  # noqa: F401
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

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MANAGED_SINCE = datetime(2026, 7, 20, tzinfo=timezone.utc)
TEMPLATE_VERSION = "jhemr-login-v1"
SENSITIVE_FIELDS = {"FPWD", "FPWD_SM", "PASSWORD", "USER_PWD", "USER_PWD_SM", "NAME", "ID_NO", "PHONE"}
ELIGIBLE_CLASSIFICATIONS = {"doctor", "nurse", "pharmacist"}
STAFF_GROUP_SOURCE_TABLE = "COMM.STAFF_VS_GROUP"

# ── parts 兼容重导出（同一对象身份；消费者与测试零改动）──────────────────
from .identity_sync_parts.account_state import (  # noqa: F401,E402
    _latest_executed_disable_at,
    _origin_disable_evidence,
    _process_account_state_person,
    _record_state_attempt,
)
from .identity_sync_parts.candidate_actions import (  # noqa: F401,E402
    _check_hmac_key_nonempty,
    _process_deactivate_candidate,
    _process_single_candidate,
    check_write_gates,
    run_gate_checks,
    run_validation_batch,
)
from .identity_sync_parts.candidates import (  # noqa: F401,E402
    _account_state_actions_enabled,
    _latest_attempt,
    _latest_decisions_by_person,
    _missing_retry_targets,
    _modified_employee_times,
    _person_is_protected,
    _protected_target_accounts,
    select_account_state_actions,
    select_deactivate_candidates,
    select_nightly_candidates,
)
from .identity_sync_parts.classify import (  # noqa: F401,E402
    _compute_change_stats,
    _display_name,
    _get_person_depts,
    _get_role_mapping,
    _register_managed,
    check_thresholds,
)
from .identity_sync_parts.foundation import (  # noqa: F401,E402
    _action_hash,
    _mask_emp_no,
    _now,
    _now_shanghai,
    _strip_sensitive,
    acquire_lock,
    check_circuit_breaker,
    record_failure,
    record_success,
    release_lock,
)

'''

kept = ["_fetch_jhemr_existing_emp_nos", "run_nightly_pipeline",
        "_apply_cdms_target", "_apply_jhemr_target",
        "_readback_cdms_target", "_readback_jhemr_target"]
text = HEADER + "\n\n".join(block(*funcs[n]) for n in kept) + "\n"
io.open(SRC, "w", encoding="utf-8", newline="\n").write(text)
print("facade written", len(text.splitlines()), "lines")

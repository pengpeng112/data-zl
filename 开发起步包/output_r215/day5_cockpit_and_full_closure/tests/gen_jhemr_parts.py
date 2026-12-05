# -*- coding: utf-8 -*-
"""D5 机械抽取脚本：从 jhemr_identity_adapter.py 原文件按行区间生成 mixin parts。

仅本包拆分用；生成后人工核对再删除。行区间来自执行会话对原文件的通读。
"""
import io, os

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..",
                   "backend", "app", "services", "jhemr_identity_adapter.py")
DST = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..",
                   "backend", "app", "services", "jhemr_identity_parts")

lines = io.open(SRC, encoding="utf-8").read().splitlines()


def block(a, b):  # 1-based inclusive
    return "\n".join(lines[a - 1:b])


LIFECYCLE_HEADER = '''# -*- coding: utf-8 -*-
"""连接生命周期 Mixin：SSH 隧道 + psycopg 连接 + 读写原语。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
严格主机校验（StrictHostKeyChecking/UserKnownHostsFile）保持原样。
"""

from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
from typing import Any

from .errors import JhemrIdentityError
from .helpers import _resolve_credentials


class ConnectionMixin:
'''

READ_HEADER = '''# -*- coding: utf-8 -*-
"""受控读取与 dry-run 计划 Mixin：快照/基线/规范化（只读，无写事务）。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
"""

from __future__ import annotations

from typing import Any

from .constants import (
    CONTROL_MODE_DEFAULTS,
    ROLE_GROUP_MAP,
    SENSITIVE_USER_FIELDS,
    SUBLOGIN_DEFAULTS,
    SUBSIGN_DEFAULTS,
)
from .errors import JhemrIdentityError
from .helpers import _mask


class ReadPlansMixin:
'''

WRITE_HEADER = '''# -*- coding: utf-8 -*-
"""写动作 Mixin：全量建户/幂等对齐/密码初始化（单事务 + 提交前回读）。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
"""

from __future__ import annotations

from typing import Any

from ..identity_password import compute_password_fields, get_shanghai_date_str
from .constants import (
    CONTROL_MODE_DEFAULTS,
    ROLE_GROUP_MAP,
    SUBLOGIN_DEFAULTS,
    SUBSIGN_DEFAULTS,
    TEMPLATE_VERSION,
)
from .errors import JhemrIdentityError


class WriteActionsMixin:
'''

BATCH_HEADER = '''# -*- coding: utf-8 -*-
"""定向批量动作 Mixin：职称/科室/登录签名缺口/锁定与受控恢复（单事务批次）。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
"""

from __future__ import annotations

from typing import Any

from ..identity_password import compute_password_fields, get_shanghai_date_str
from .constants import ACCOUNT_STATUS_ACTIVE, ACCOUNT_STATUS_LOCKED, CONTROL_MODE_DEFAULTS
from .errors import JhemrIdentityError
from .helpers import _normalize_raw_time


class BatchActionsMixin:
'''

files = {
    "lifecycle.py": (LIFECYCLE_HEADER, [
        (265, 278),   # connect
        (280, 290),   # close
        (292, 294),   # __enter__
        (296, 297),   # __exit__
        (299, 302),   # _free_local_port
        (304, 365),   # _start_tunnel
        (367, 381),   # _stop_tunnel
        (383, 417),   # _open_db_connection
        (419, 422),   # _ensure_conn
        (424, 437),   # _fetch_all
        (439, 441),   # _fetch_one
        (687, 694),   # _execute_write
    ]),
    "read_plans.py": (READ_HEADER, [
        (445, 449),   # snapshot_user
        (451, 456),   # user_exists
        (458, 468),   # snapshot_user_dept
        (470, 480),   # snapshot_role_groups
        (482, 489),   # snapshot_control_mode
        (491, 498),   # snapshot_sublogin
        (500, 507),   # snapshot_subsign
        (509, 520),   # get_baseline_accounts
        (1404, 1413), # read_account_state
        (1644, 1677), # dry_run_single_user
        (1681, 1698), # _normalize_inputs
        (1700, 1704), # _fetch_user
        (1706, 1711), # _existing_dept_codes
        (1713, 1720), # _mask_user_row
        (1722, 1723), # _jsonable
        (1725, 1729), # _jsonable_value
    ]),
    "write_actions.py": (WRITE_HEADER, [
        (525, 685),   # create_user_full
        (696, 749),   # _verify_creation
        (751, 794),   # _fill_sign_gaps_for_logins
        (796, 831),   # _refresh_control_mode_way_lists
        (835, 985),   # align_existing_user
        (1584, 1640), # reset_existing_password
    ]),
    "batch_actions.py": (BATCH_HEADER, [
        (987, 1040),  # update_education_title_only
        (1042, 1175), # apply_user_dept_changes
        (1177, 1344), # apply_login_sign_gaps
        (1346, 1402), # lock_account
        (1415, 1525), # unlock_account
        (1527, 1582), # update_education_titles_only
    ]),
}

os.makedirs(DST, exist_ok=True)
for name, (header, ranges) in files.items():
    body = "\n\n".join(block(a, b) for a, b in ranges)
    text = header + body + "\n"
    with io.open(os.path.join(DST, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(name, "written", len(text.splitlines()), "lines")

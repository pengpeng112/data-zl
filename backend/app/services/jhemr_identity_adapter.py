"""JHEMR (Vastbase / PostgreSQL-compatible) identity account adapter.

Creates a missing account or idempotently aligns an existing account across
``users``, ``user_dept``, ``jhauth_user_vs_role_group``,
``users_control_mode``, ``users_sublogin`` and ``users_subsign`` for tenant
``49557032X``.

Hard rules:
- Existing department and role bindings are additive: never DELETE and never
  remove or replace historical bindings.
- New-account creation and an explicitly requested existing-account password
  reset use the controlled SM4 secret path and the password-write gate.
- Never write ``jhauth_user_vs_role`` or ``jhauth_user_vs_permission``.
- One transaction per operation; read-back before COMMIT and full ROLLBACK on
  any failure.
- All SQL is parameterized (``%s``); no string interpolation of values.
- Audit-safe: passwords and personal identifiers are masked before any row
  leaves this module; credential file contents are never logged.

Connection: the database is only reachable through the platform SSH jump host
(``root@10.10.8.83`` by default, public-key auth). ``connect()`` opens a local
``ssh -L`` forward and psycopg connects to ``127.0.0.1:<local_port>``.  The
tunnel enforces ``StrictHostKeyChecking=yes`` with ``UserKnownHostsFile``
(implementation in ``jhemr_identity_parts/lifecycle.py``; kept fail-closed).

Live schema note: ``user_dept`` and ``jhauth_user_vs_role_group`` are keyed by
``user_id`` (FK -> ``users.user_id``), not by ``db_user``. The adapter therefore
resolves ``db_user -> user_id`` from ``users`` first and uses ``user_id`` for
all child-table reads and inserts.

215 Day5 拆分说明：
  实现移至 jhemr_identity_parts/*（constants/helpers/errors + 三个 Mixin：
  lifecycle 连接与读写原语、read_plans 受控读取与 dry-run、write_actions
  建户/对齐/密码、batch_actions 定向批量动作）。本文件保留单一类对象
  ``JhemrIdentityAdapter``（Mixin 组合，类身份不变）与旧命名空间全量兼容
  重导出；消费者与测试（含伪造子类/实例替换）零改动。
"""

from __future__ import annotations

import os
import subprocess
import threading
from typing import Any

from .identity_password import compute_password_fields, get_shanghai_date_str  # noqa: F401
from .jhemr_identity_parts.batch_actions import BatchActionsMixin
from .jhemr_identity_parts.constants import (  # noqa: F401
    ACCOUNT_STATUS_ACTIVE,
    ACCOUNT_STATUS_LOCKED,
    CONTROL_MODE_DEFAULTS,
    FORBIDDEN_WRITE_TABLES,
    JHEMR_HOSPITAL_NO,
    ROLE_CHAIN,
    ROLE_GROUP_MAP,
    SENSITIVE_USER_FIELDS,
    SUBLOGIN_DEFAULTS,
    SUBSIGN_DEFAULTS,
    TEMPLATE_VERSION,
    WRITE_POLICY,
    _DEFAULT_DB_HOST,
    _DEFAULT_DB_NAME,
    _DEFAULT_DB_PORT,
    _DEFAULT_JUMP_KEY,
    _DEFAULT_KNOWN_HOSTS,
)
from .jhemr_identity_parts.errors import JhemrIdentityError  # noqa: F401
from .jhemr_identity_parts.helpers import (  # noqa: F401
    _mask,
    _normalize_raw_time,
    _resolve_credentials,
    _way_csv,
)
from .jhemr_identity_parts.lifecycle import ConnectionMixin
from .jhemr_identity_parts.read_plans import ReadPlansMixin
from .jhemr_identity_parts.write_actions import WriteActionsMixin


class JhemrIdentityAdapter(ConnectionMixin, ReadPlansMixin, WriteActionsMixin, BatchActionsMixin):
    """Idempotent, insert-only JHEMR identity account adapter.

    The adapter is a context manager::

        with JhemrIdentityAdapter(credential_ref="file:///etc/.../jhemr_identity_sync.write") as jhemr:
            plan = jhemr.dry_run_single_user(emp_no, "doctor", ["A001"], "001")
    """

    HOSPITAL_NO_DEFAULT = JHEMR_HOSPITAL_NO
    WRITE_POLICY = WRITE_POLICY

    def __init__(
        self,
        credential_ref: str,
        hospital_no: str = JHEMR_HOSPITAL_NO,
        jump_host: str = "10.10.8.83",
        jump_port: int = 22,
        jump_user: str = "root",
        jump_key: str | None = None,
        *,
        db_host: str | None = None,
        db_port: int | None = None,
        db_name: str | None = None,
        known_hosts: str | None = None,
        connect_timeout: int = 10,
        statement_timeout_ms: int = 30_000,
        password_secret_ref: str = "",
        password_write_enabled: bool = False,
        sync_operator_id: str = "IDENTITY_SYNC",
    ) -> None:
        self.credential_ref = credential_ref
        self.hospital_no = hospital_no or JHEMR_HOSPITAL_NO
        self.jump_host = jump_host
        self.jump_port = int(jump_port)
        self.jump_user = jump_user
        self.jump_key = jump_key or os.environ.get("APP_SSH_JUMP_KEY") or _DEFAULT_JUMP_KEY
        self.db_host = db_host or os.environ.get("APP_JHEMR_DB_HOST") or _DEFAULT_DB_HOST
        self.db_port = int(db_port or os.environ.get("APP_JHEMR_DB_PORT") or _DEFAULT_DB_PORT)
        self.db_name = db_name or os.environ.get("APP_JHEMR_DB_NAME") or _DEFAULT_DB_NAME
        self.known_hosts = known_hosts or os.environ.get("APP_SSH_KNOWN_HOSTS") or _DEFAULT_KNOWN_HOSTS
        self.connect_timeout = int(connect_timeout)
        self.statement_timeout_ms = int(statement_timeout_ms)
        self.password_secret_ref = password_secret_ref
        self.password_write_enabled = bool(password_write_enabled)
        self.sync_operator_id = sync_operator_id

        self._conn: Any = None
        self._driver: str | None = None
        self._tunnel: subprocess.Popen | None = None
        self._local_port: int | None = None
        self._lock = threading.Lock()

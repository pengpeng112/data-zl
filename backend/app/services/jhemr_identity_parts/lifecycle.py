# -*- coding: utf-8 -*-
"""连接生命周期 Mixin：SSH 隧道 + psycopg 连接 + 读写原语。

215 Day5 拆分自 jhemr_identity_adapter（方法体零改动搬运）。
严格主机校验（StrictHostKeyChecking/UserKnownHostsFile）保持原样。
"""

from __future__ import annotations

import os
import socket
import subprocess
import time
from typing import TYPE_CHECKING, Any

from .errors import JhemrIdentityError
from .helpers import _resolve_credentials

if TYPE_CHECKING:  # 仅类型注解；运行时避免与门面循环导入
    from ..jhemr_identity_adapter import JhemrIdentityAdapter


class ConnectionMixin:
    def connect(self) -> Any:
        """Open the SSH tunnel (if needed) and the psycopg connection."""
        with self._lock:
            if self._conn is not None:
                return self._conn
            direct = os.environ.get("APP_IDENTITY_SYNC_DIRECT_CONNECTION", "").strip().lower() in {"1", "true", "yes"}
            if not direct and self._tunnel is None:
                self._start_tunnel()
            try:
                self._open_db_connection(direct=direct)
            except Exception:
                self._stop_tunnel()
                raise
            return self._conn

    def close(self) -> None:
        """Close the database connection and tear down the SSH tunnel."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
                self._driver = None
            self._stop_tunnel()

    def __enter__(self) -> "JhemrIdentityAdapter":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _free_local_port(self) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def _start_tunnel(self) -> None:
        local_port = self._free_local_port()
        cmd = [
            "ssh",
            "-N",
            "-p", str(self.jump_port),
            "-i", self.jump_key,
            "-L", f"127.0.0.1:{local_port}:{self.db_host}:{self.db_port}",
            "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={self.known_hosts}",
            "-o", f"ConnectTimeout={self.connect_timeout}",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
            f"{self.jump_user}@{self.jump_host}",
        ]
        creationflags = 0
        if os.name == "nt":  # keep the helper console hidden on Windows
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )
        # A6：原 0.5s 单次 sleep 检测不到稍晚退出的隧道。改为等待循环：
        # ≤10s、0.2s 间隔，本地转发端口可接受连接即就绪；进程退出则读取
        # stderr 尾行给出可诊断错误（fail closed）。
        deadline = time.monotonic() + 10.0
        ready = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                stderr_tail = ""
                try:
                    stderr_tail = (proc.stderr.read() or b"").decode("utf-8", "replace").strip()[-300:]
                except Exception:
                    pass
                raise JhemrIdentityError(
                    f"SSH tunnel to {self.jump_host}:{self.jump_port} exited early: "
                    f"{stderr_tail}"
                )
            try:
                with socket.create_connection(("127.0.0.1", local_port), timeout=0.5):
                    ready = True
                    break
            except OSError:
                time.sleep(0.2)
        if not ready:
            proc.terminate()
            stderr_tail = ""
            try:
                stderr_tail = (proc.stderr.read() or b"").decode("utf-8", "replace").strip()[-300:]
            except Exception:
                pass
            raise JhemrIdentityError(
                f"SSH tunnel to {self.jump_host}:{self.jump_port} not ready within 10s: "
                f"{stderr_tail}"
            )
        self._tunnel = proc
        self._local_port = local_port

    def _stop_tunnel(self) -> None:
        proc = self._tunnel
        self._tunnel = None
        self._local_port = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass

    def _open_db_connection(self, *, direct: bool = False) -> None:
        user, password = _resolve_credentials(self.credential_ref)
        options = f"-c statement_timeout={self.statement_timeout_ms}"
        try:
            import psycopg
            from psycopg.rows import dict_row

            conn = psycopg.connect(
                host=self.db_host if direct else "127.0.0.1",
                port=self.db_port if direct else self._local_port,
                dbname=self.db_name,
                user=user,
                password=password,
                options=options,
                connect_timeout=self.connect_timeout,
            )
            self._driver = "psycopg"
            self._dict_row = dict_row
        except ImportError:
            import psycopg2
            import psycopg2.extras

            conn = psycopg2.connect(
                host=self.db_host if direct else "127.0.0.1",
                port=self.db_port if direct else self._local_port,
                dbname=self.db_name,
                user=user,
                password=password,
                options=options,
                connect_timeout=self.connect_timeout,
            )
            conn.autocommit = False
            self._driver = "psycopg2"
            self._dict_row = psycopg2.extras.RealDictCursor
        self._conn = conn

    def _ensure_conn(self) -> Any:
        if self._conn is None:
            self.connect()
        return self._conn

    def _fetch_all(self, sql: str, params: tuple) -> list[dict[str, Any]]:
        conn = self._ensure_conn()
        cur = conn.cursor(row_factory=self._dict_row)
        try:
            cur.execute(sql, params)
            # Vastbase may expose unquoted column labels in upper case even
            # through a PostgreSQL-compatible driver. Internal adapter logic
            # uses canonical lower-case schema names.
            return [
                {str(key).lower(): value for key, value in dict(row).items()}
                for row in cur.fetchall()
            ]
        finally:
            cur.close()

    def _fetch_one(self, sql: str, params: tuple) -> dict[str, Any] | None:
        rows = self._fetch_all(sql, params)
        return rows[0] if rows else None

    def _execute_write(self, sql: str, params: tuple) -> int:
        conn = self._ensure_conn()
        cur = conn.cursor()
        try:
            cur.execute(sql, params)
            return int(cur.rowcount or 0)
        finally:
            cur.close()

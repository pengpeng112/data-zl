"""Unit tests for the CDMS multi-department sync (r224).

Pure logic / fake-cursor driven — no real Oracle, no test database, no
production connection. Covers:

- ``build_cdms_dept_plan``: multi-dept adds, idempotent skips, no-account
  skip, TARGET_TOFFIM-missing departments (040468/040469) never written;
- ``sync_cdms_user_depts_daily``: misconfigured/observe/disabled/semantics
  fail-closed zero-connection paths, plan_only, no_changes, success, failure;
- ``CdmsIdentityAdapter``: ``apply_user_dept_changes`` bind-variable-only,
  FTYPE='2'-only writes, pre-commit read-back + rollback, per-``FOFFIN``
  independent ``HOSPITALFOFFN`` rows, and ``align_existing_user`` multi-dept.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.core.config import settings
from app.services import identity_cdms_dept_sync as service
from app.services.cdms_identity_adapter import (
    CdmsIdentityAdapter,
    _ensure_hospitalfoffn_for_dept,
)


@pytest.fixture(autouse=True)
def clean_test_database():
    """Override the root conftest DB fixture: this file is fully isolated."""
    yield


# ---------------------------------------------------------------------------
# Fake Oracle infrastructure (description + rows + rowcount + commit/rollback)
# ---------------------------------------------------------------------------


class FakeResultSet:
    def __init__(self, description=None, rows=None, rowcount=0):
        self.description = description
        self.rows = list(rows or [])
        self.rowcount = rowcount


class FakeOracleConnection:
    def __init__(self, results):
        self.results = list(results)
        self.executed: list[tuple[str, dict | None]] = []
        self.commits = 0
        self.rollbacks = 0

    def cursor(self, *args, **kwargs):
        return FakeOracleCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeOracleCursor:
    def __init__(self, conn: FakeOracleConnection):
        self._conn = conn
        self.rowcount = -1
        self.description = None
        self._rows: list[tuple] = []
        self.closed = False

    def execute(self, sql, params=None):
        self._conn.executed.append((sql, params))
        result = self._conn.results.pop(0) if self._conn.results else FakeResultSet()
        self.description = result.description
        self.rowcount = result.rowcount
        self._rows = list(result.rows)

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        rows = self._rows
        self._rows = []
        return rows

    def close(self):
        self.closed = True


def _make_adapter(results) -> tuple[CdmsIdentityAdapter, FakeOracleConnection]:
    adapter = CdmsIdentityAdapter(
        credential_ref="file:///tmp/fake-cdms-cred",
        jump_host="127.0.0.1",
        jump_port=22,
        jump_user="u",
        jump_key=None,
        oracle_client_lib="/opt/oracle",
    )
    conn = FakeOracleConnection(results)
    adapter._conn = conn  # bypass connect(): no tunnel, no real driver
    return adapter, conn


def _inserts(conn):
    return [entry for entry in conn.executed if entry[0].upper().startswith("INSERT")]


# ---------------------------------------------------------------------------
# build_cdms_dept_plan
# ---------------------------------------------------------------------------


def _expected(emp_depts):
    return {emp: {"depts": depts, "primary": depts[0]} for emp, depts in emp_depts.items()}


def test_build_plan_adds_missing_auth_and_foffn_rows():
    expected = _expected({"E1": ["D1", "D2"]})
    plan = service.build_cdms_dept_plan(
        expected,
        {"E1"},
        {"E1": {"D1"}},
        {"E1": {"D1"}},
        {"D1": "I", "D2": "O"},
    )
    assert plan["auth_dept_adds"] == [("E1", "D2")]
    assert plan["foffn_adds"] == [("E1", "D2", "O")]
    assert plan["skipped_equal"] == 0
    assert plan["skipped_missing_dict"] == 0


def test_build_plan_idempotent_when_already_aligned():
    expected = _expected({"E1": ["D1", "D2"]})
    plan = service.build_cdms_dept_plan(
        expected,
        {"E1"},
        {"E1": {"D1", "D2"}},
        {"E1": {"D1", "D2"}},
        {"D1": "I", "D2": "O"},
    )
    assert plan["auth_dept_adds"] == []
    assert plan["foffn_adds"] == []
    assert plan["skipped_equal"] == 1


def test_build_plan_counts_people_without_cdms_account():
    expected = _expected({"E1": ["D1"], "E2": ["D1"]})
    plan = service.build_cdms_dept_plan(
        expected, {"E1"}, {}, {}, {"D1": "I"},
    )
    assert plan["skipped_no_user"] == 1
    assert plan["auth_dept_adds"] == [("E1", "D1")]
    assert plan["foffn_adds"] == [("E1", "D1", "I")]


def test_build_plan_skips_departments_missing_from_toffim():
    expected = _expected({"E1": ["D1", "040468", "040469"]})
    plan = service.build_cdms_dept_plan(
        expected,
        {"E1"},
        {"E1": {"D1"}},
        {"E1": {"D1"}},
        {"D1": "I"},
    )
    # 孤儿科室绝不生成写动作
    assert plan["auth_dept_adds"] == []
    assert plan["foffn_adds"] == []
    assert plan["skipped_missing_dict"] == 2
    assert plan["missing_target_dict_depts"] == ["040468", "040469"]
    assert plan["missing_target_dict_dept_count"] == 2
    assert plan["skipped_equal"] == 0


def test_build_plan_missing_dict_blocks_equal_count():
    expected = _expected({"E1": ["D1", "040468"]})
    plan = service.build_cdms_dept_plan(
        expected, {"E1"}, {"E1": {"D1"}}, {"E1": {"D1"}}, {"D1": "I"},
    )
    assert plan["skipped_equal"] == 0
    assert plan["skipped_missing_dict"] == 1


# ---------------------------------------------------------------------------
# sync_cdms_user_depts_daily
# ---------------------------------------------------------------------------


@pytest.fixture
def write_config(monkeypatch):
    from app.services.identity_hmac import reset_key_cache

    monkeypatch.setenv("TEST_CDMS_DEPT_HMAC", "unit-test-cdms-dept-key")
    monkeypatch.setattr(settings, "identity_hmac_key_ref", "env:TEST_CDMS_DEPT_HMAC")
    reset_key_cache()
    monkeypatch.setattr(settings, "identity_run_mode", "full")
    monkeypatch.setattr(settings, "identity_sync_enabled", True)
    monkeypatch.setattr(settings, "identity_cdms_dept_sync_enabled", True)
    monkeypatch.setattr(settings, "identity_cdms_fid_semantics_confirmed", True)


def _snapshot(users=(), auth=None, foffn=None, toffim=None):
    return {
        "target_users": set(users),
        "target_auth_depts": auth or {},
        "target_foffn_depts": foffn or {},
        "target_toffim": toffim or {},
        "counts": {"target_users": len(users)},
    }


def _wire(monkeypatch, expected, snapshot, adapter=None):
    adapter = adapter or MagicMock()
    adapter.fetch_dept_sync_snapshot.return_value = snapshot
    monkeypatch.setattr(service, "_read_expected_platform", lambda db: expected)
    monkeypatch.setattr(service, "_adapter", lambda: adapter)
    return adapter


def test_missing_audit_context_is_misconfigured():
    result = service.sync_cdms_user_depts_daily(run_id=None, db=None)
    assert result["status"] == "misconfigured"
    assert "audit_config" in result["error_classes"]


def test_observe_mode_blocks_with_zero_connection(monkeypatch):
    monkeypatch.setattr(settings, "identity_run_mode", "observe")
    called = []
    monkeypatch.setattr(service, "_adapter", lambda: called.append(1))
    result = service.sync_cdms_user_depts_daily(run_id="R-OBS", db=MagicMock())
    assert result["status"] == "skipped"
    assert result["reason"] == "run_mode_observe"
    assert called == []


def test_identity_sync_disabled_blocks_before_connect(write_config, monkeypatch):
    monkeypatch.setattr(settings, "identity_sync_enabled", False)
    called = []
    monkeypatch.setattr(service, "_adapter", lambda: called.append(1))
    result = service.sync_cdms_user_depts_daily(run_id="R-DIS", db=MagicMock())
    assert result["status"] == "skipped"
    assert result["reason"] == "identity_sync_disabled"
    assert called == []


def test_cdms_dept_sync_disabled_by_default_blocks_before_connect(write_config, monkeypatch):
    from app.core.config import Settings

    assert Settings.model_fields["identity_cdms_dept_sync_enabled"].default is False
    monkeypatch.setattr(settings, "identity_cdms_dept_sync_enabled", False)
    called = []
    monkeypatch.setattr(service, "_adapter", lambda: called.append(1))
    result = service.sync_cdms_user_depts_daily(run_id="R-CDMS-DIS", db=MagicMock())
    assert result["status"] == "skipped"
    assert result["reason"] == "cdms_dept_sync_disabled"
    assert called == []


def test_cdms_semantics_not_confirmed_blocks_before_connect(write_config, monkeypatch):
    monkeypatch.setattr(settings, "identity_cdms_fid_semantics_confirmed", False)
    called = []
    monkeypatch.setattr(service, "_adapter", lambda: called.append(1))
    result = service.sync_cdms_user_depts_daily(run_id="R-SEM", db=MagicMock())
    assert result["status"] == "skipped"
    assert result["reason"] == "cdms_fid_semantics_not_confirmed"
    assert called == []


def test_no_managed_persons_is_success(monkeypatch, write_config):
    monkeypatch.setattr(service, "_read_expected_platform", lambda db: {})
    result = service.sync_cdms_user_depts_daily(run_id="R-EMPTY", db=MagicMock())
    assert result["status"] == "success"
    assert result["reason"] == "no_managed_persons"


def test_plan_only_writes_neither_target_nor_audit(write_config, monkeypatch):
    adapter = _wire(
        monkeypatch,
        _expected({"E1": ["D1", "D2"]}),
        _snapshot({"E1"}, {"E1": {"D1"}}, {"E1": {"D1"}}, {"D1": "I", "D2": "O"}),
    )
    created = []
    monkeypatch.setattr(service, "create_action", lambda *a, **k: created.append(k) or MagicMock())

    result = service.sync_cdms_user_depts_daily(
        run_id="R-PLAN", db=MagicMock(), plan_only=True,
    )

    assert result["status"] == "success"
    assert result["reason"] == "plan_only"
    assert result["planned_count"] == 2
    adapter.apply_user_dept_changes.assert_not_called()
    assert created == []


def test_no_changes_is_idempotent_success(write_config, monkeypatch):
    adapter = _wire(
        monkeypatch,
        _expected({"E1": ["D1"]}),
        _snapshot({"E1"}, {"E1": {"D1"}}, {"E1": {"D1"}}, {"D1": "I"}),
    )
    result = service.sync_cdms_user_depts_daily(run_id="R-NONE", db=MagicMock())

    assert result["status"] == "success"
    assert result["reason"] == "no_changes"
    assert result["skipped_equal"] == 1
    adapter.apply_user_dept_changes.assert_not_called()


def test_missing_dict_departments_reported_and_no_write(write_config, monkeypatch):
    adapter = _wire(
        monkeypatch,
        _expected({"E1": ["D1", "040468", "040469"]}),
        _snapshot({"E1"}, {"E1": {"D1"}}, {"E1": {"D1"}}, {"D1": "I"}),
    )
    created = []
    monkeypatch.setattr(service, "create_action", lambda *a, **k: created.append(k) or MagicMock())

    result = service.sync_cdms_user_depts_daily(run_id="R-MISS", db=MagicMock())

    assert result["status"] == "success"
    assert result["reason"] == "no_changes"
    assert result["skipped_missing_dict"] == 2
    assert result["missing_target_dict_depts"] == ["040468", "040469"]
    assert result["missing_target_dict_dept_count"] == 2
    adapter.apply_user_dept_changes.assert_not_called()
    assert created == []


def test_success_creates_audit_actions_and_closes_executed(write_config, monkeypatch):
    adapter = _wire(
        monkeypatch,
        _expected({"E1": ["D1", "D2"]}),
        _snapshot({"E1"}, {"E1": {"D1"}}, {"E1": {"D1"}}, {"D1": "I", "D2": "O"}),
    )
    adapter.apply_user_dept_changes.return_value = {
        "status": "success", "auth_dept_rows_added": 1, "foffn_rows_added": 1,
    }
    created = []
    monkeypatch.setattr(
        service, "create_action", lambda *a, **k: created.append(k) or MagicMock(),
    )
    finished = []
    monkeypatch.setattr(
        service, "finish_action",
        lambda db, row, **k: finished.append(k.get("status")),
    )
    monkeypatch.setattr(service, "compute_account_fingerprint", lambda *a: "fp")

    result = service.sync_cdms_user_depts_daily(run_id="R-OK", db=MagicMock())

    assert result["status"] == "success"
    assert result["planned_count"] == 2
    assert result["auth_dept_rows_added"] == 1
    assert result["foffn_rows_added"] == 1
    assert {c["action_type"] for c in created} == {
        "cdms_auth_dept_add", "cdms_foffn_dept_add",
    }
    assert all(c["target_system"] == "CDMS" for c in created)
    call = adapter.apply_user_dept_changes.call_args.kwargs
    assert call["auth_dept_adds"] == [("E1", "D2")]
    assert call["foffn_adds"] == [("E1", "D2", "O")]
    assert finished.count("executed") == 2


def test_target_write_failure_marks_all_actions_failed(write_config, monkeypatch):
    adapter = _wire(
        monkeypatch,
        _expected({"E1": ["D1", "D2"]}),
        _snapshot({"E1"}, {"E1": {"D1"}}, {"E1": {"D1"}}, {"D1": "I", "D2": "O"}),
    )
    adapter.apply_user_dept_changes.side_effect = RuntimeError("ORA-00001")
    monkeypatch.setattr(service, "create_action", lambda *a, **k: MagicMock())
    finished = []
    monkeypatch.setattr(
        service, "finish_action",
        lambda db, row, **k: finished.append(k.get("status")),
    )
    monkeypatch.setattr(service, "compute_account_fingerprint", lambda *a: "fp-long-enough")

    result = service.sync_cdms_user_depts_daily(run_id="R-FAIL", db=MagicMock())

    assert result["status"] == "failed"
    assert result["failed"] == 2
    assert "target_write" in result["error_classes"]
    assert finished.count("failed") == 2
    assert len(result["failed_fingerprints"]) == 2


# ---------------------------------------------------------------------------
# CdmsIdentityAdapter.apply_user_dept_changes
# ---------------------------------------------------------------------------


def test_apply_user_dept_changes_ftype2_only_and_commit():
    adapter, conn = _make_adapter([
        FakeResultSet(rows=[(0,)]),       # AUTHMAPPING (E1,D1) count
        FakeResultSet(rowcount=1),        # INSERT AUTHMAPPING
        FakeResultSet(rows=[(0,)]),       # HOSPITALFOFFN (E1,D1) count
        FakeResultSet(),                  # SAVEPOINT sp_hospitalfoffn
        FakeResultSet(rowcount=1),        # INSERT HOSPITALFOFFN
        FakeResultSet(rows=[(1,)]),       # read-back AUTHMAPPING >= 1
        FakeResultSet(rows=[(1,)]),       # read-back HOSPITALFOFFN >= 1
    ])
    result = adapter.apply_user_dept_changes(
        auth_dept_adds=[("E1", "D1")],
        foffn_adds=[("E1", "D1", "I")],
    )

    assert result == {
        "status": "success", "auth_dept_rows_added": 1, "foffn_rows_added": 1,
    }
    assert conn.commits == 1 and conn.rollbacks == 0

    inserts = _inserts(conn)
    assert len(inserts) == 2
    auth_insert = next(sql for sql, _ in inserts if "AUTHMAPPING" in sql)
    assert "'2'" in auth_insert
    assert "'8'" not in auth_insert and "'32'" not in auth_insert
    # All data statements bind variables (SAVEPOINT has none by design).
    for sql, params in conn.executed:
        upper = sql.upper()
        if upper.startswith(("INSERT", "SELECT", "UPDATE")):
            assert params is not None, sql
    assert all("8" != str(v) and "32" != str(v) for _, p in inserts for v in (p or {}).values())


def test_apply_user_dept_changes_readback_mismatch_rolls_back():
    adapter, conn = _make_adapter([
        FakeResultSet(rows=[(0,)]),       # AUTHMAPPING count
        FakeResultSet(rowcount=1),        # INSERT AUTHMAPPING
        FakeResultSet(rows=[(0,)]),       # HOSPITALFOFFN count
        FakeResultSet(),                  # SAVEPOINT
        FakeResultSet(rowcount=1),        # INSERT HOSPITALFOFFN
        FakeResultSet(rows=[(0,)]),       # read-back AUTHMAPPING → 0
    ])
    with pytest.raises(RuntimeError, match="cdms_dept_readback_mismatch"):
        adapter.apply_user_dept_changes(
            auth_dept_adds=[("E1", "D1")],
            foffn_adds=[("E1", "D1", "I")],
        )
    assert conn.rollbacks == 1 and conn.commits == 0


def test_apply_user_dept_changes_skips_existing_auth_pair():
    adapter, conn = _make_adapter([
        FakeResultSet(rows=[(1,)]),       # AUTHMAPPING already exists
        FakeResultSet(rows=[(1,)]),       # HOSPITALFOFFN already exists
        FakeResultSet(rows=[(1,)]),       # read-back AUTHMAPPING
        FakeResultSet(rows=[(1,)]),       # read-back HOSPITALFOFFN
    ])
    result = adapter.apply_user_dept_changes(
        auth_dept_adds=[("E1", "D1")],
        foffn_adds=[("E1", "D1", "I")],
    )
    assert result["auth_dept_rows_added"] == 0
    assert result["foffn_rows_added"] == 0
    assert _inserts(conn) == []
    assert conn.commits == 1


# ---------------------------------------------------------------------------
# _ensure_hospitalfoffn_for_dept / align_existing_user multi-department
# ---------------------------------------------------------------------------


def test_ensure_hospitalfoffn_for_dept_inserts_each_foffin_independently():
    adapter, conn = _make_adapter([
        FakeResultSet(rows=[(0,)]), FakeResultSet(), FakeResultSet(rowcount=1),
        FakeResultSet(rows=[(0,)]), FakeResultSet(), FakeResultSet(rowcount=1),
    ])
    cursor = conn.cursor()
    first = _ensure_hospitalfoffn_for_dept(
        cursor, emp_no="E1", dept_code="D1", hospital_area="A00001", dept_type="I",
    )
    second = _ensure_hospitalfoffn_for_dept(
        cursor, emp_no="E1", dept_code="D2", hospital_area="A00001", dept_type="O",
    )

    assert first["action"] == "insert" and first["foffin"] == "D1" and first["free1"] == "I"
    assert second["action"] == "insert" and second["foffin"] == "D2" and second["free1"] == "O"
    inserts = _inserts(conn)
    assert len(inserts) == 2
    assert [p["dept"] for _, p in inserts] == ["D1", "D2"]
    # Exact pair check binds the same person but different FOFFIN.
    count_sqls = [entry for entry in conn.executed if "COUNT(*)" in entry[0]]
    assert [p["dept"] for _, p in count_sqls] == ["D1", "D2"]


def test_ensure_hospitalfoffn_for_dept_exact_pair_exists_skips():
    adapter, conn = _make_adapter([FakeResultSet(rows=[(1,)])])
    cursor = conn.cursor()
    result = _ensure_hospitalfoffn_for_dept(
        cursor, emp_no="E1", dept_code="D1", hospital_area="A00001", dept_type="I",
    )
    assert result == {"action": "skip", "reason": "exists"}
    assert _inserts(conn) == []


def _auth_row(ftype: str, value: str):
    return (f"pk-{ftype}-{value}", "E1", "admin", None, ftype, value, ftype, "0")


def test_align_existing_user_adds_multiple_foffin_rows():
    adapter, conn = _make_adapter([
        FakeResultSet(rows=[(1,)]),                          # COUNT emp
        FakeResultSet(rowcount=0),                           # UPDATE FDEPT
        FakeResultSet(rowcount=0),                           # UPDATE FFREE3
        FakeResultSet(rows=[_auth_row("2", "D1")]),          # SELECT AUTH existing
        FakeResultSet(rowcount=1),                           # INSERT (2,D2)
        FakeResultSet(rowcount=1),                           # INSERT (3,100005)
        FakeResultSet(rowcount=1),                           # INSERT (5,A00001)
        FakeResultSet(rowcount=1),                           # INSERT (10,1)
        FakeResultSet(rows=[                                # read-back AUTH
            _auth_row("2", "D1"), _auth_row("2", "D2"),
            _auth_row("3", "100005"), _auth_row("5", "A00001"), _auth_row("10", "1"),
        ]),
        FakeResultSet(rows=[(1,)]),                          # HOSPITALFOFFN (E1,D1) exists
        FakeResultSet(rows=[(0,)]),                          # HOSPITALFOFFN (E1,D2) missing
        FakeResultSet(),                                     # SAVEPOINT sp_toffim_ftype
        FakeResultSet(rows=[("O",)]),                        # SELECT TOFFIM
        FakeResultSet(),                                     # SAVEPOINT sp_hospitalfoffn
        FakeResultSet(rowcount=1),                           # INSERT HOSPITALFOFFN (D2)
        FakeResultSet(rows=[(1,)]),                          # read-back HOSPITALFOFFN (E1,D2)
    ])
    result = adapter.align_existing_user(
        emp_no="E1", dept_code="D1", dept_codes=["D1", "D2"], role_mapping={},
    )

    assert result["status"] == "success"
    foffn_inserts = [
        p for sql, p in _inserts(conn) if "HOSPITALFOFFN" in sql and p is not None
    ]
    assert [p["dept"] for p in foffn_inserts] == ["D2"]
    assert foffn_inserts[0]["free1"] == "O"
    assert conn.commits == 1


def test_align_existing_user_extra_foffin_readback_mismatch_rolls_back():
    adapter, conn = _make_adapter([
        FakeResultSet(rows=[(1,)]),                          # COUNT emp
        FakeResultSet(rowcount=0),                           # UPDATE FDEPT
        FakeResultSet(rowcount=0),                           # UPDATE FFREE3
        FakeResultSet(rows=[_auth_row("2", "D1")]),          # SELECT AUTH existing
        FakeResultSet(rowcount=1),                           # INSERT (2,D2)
        FakeResultSet(rowcount=1),                           # INSERT (3,100005)
        FakeResultSet(rowcount=1),                           # INSERT (5,A00001)
        FakeResultSet(rowcount=1),                           # INSERT (10,1)
        FakeResultSet(rows=[                                # read-back AUTH
            _auth_row("2", "D1"), _auth_row("2", "D2"),
            _auth_row("3", "100005"), _auth_row("5", "A00001"), _auth_row("10", "1"),
        ]),
        FakeResultSet(rows=[(1,)]),                          # HOSPITALFOFFN (E1,D1) exists
        FakeResultSet(rows=[(0,)]),                          # HOSPITALFOFFN (E1,D2) missing
        FakeResultSet(),                                     # SAVEPOINT sp_toffim_ftype
        FakeResultSet(rows=[("O",)]),                        # SELECT TOFFIM
        FakeResultSet(),                                     # SAVEPOINT sp_hospitalfoffn
        FakeResultSet(rowcount=1),                           # INSERT (suppose swallowed or phantom)
        FakeResultSet(rows=[(0,)]),                          # read-back HOSPITALFOFFN (E1,D2) = 0
    ])
    result = adapter.align_existing_user(
        emp_no="E1", dept_code="D1", dept_codes=["D1", "D2"], role_mapping={},
    )
    assert result["status"] == "failed"
    assert result["rolled_back"] is True
    assert "read-back" in result["reason"]
    assert conn.commits == 0 and conn.rollbacks == 1


def test_empty_toffim_and_empty_users_fail_closed_misconfigured(write_config, monkeypatch):
    _wire(monkeypatch, _expected({"E1": ["D1"]}), _snapshot({"E1"}, {}, {}, {}))
    r_toffim = service.sync_cdms_user_depts_daily(run_id="R-EMPTY-DICT", db=MagicMock())
    assert r_toffim["status"] == "misconfigured"

    _wire(monkeypatch, _expected({"E1": ["D1"]}), _snapshot((), {}, {}, {"D1": "I"}))
    r_users = service.sync_cdms_user_depts_daily(run_id="R-EMPTY-USER", db=MagicMock())
    assert r_users["status"] == "misconfigured"


def test_row_limit_and_pending_audit_unresolved_fail_closed(write_config, monkeypatch):
    adapter = MagicMock()
    adapter.fetch_dept_sync_snapshot.side_effect = RuntimeError("target_row_limit_exceeded")
    monkeypatch.setattr(service, "_read_expected_platform", lambda db: _expected({"E1": ["D1"]}))
    monkeypatch.setattr(service, "_adapter", lambda: adapter)
    r_limit = service.sync_cdms_user_depts_daily(run_id="R-LIMIT", db=MagicMock())
    assert r_limit["status"] == "misconfigured"

    adapter2 = _wire(
        monkeypatch,
        _expected({"E1": ["D1"]}),
        _snapshot({"E1"}, {"E1": {"D1"}}, {"E1": {"D1"}}, {"D1": "I"}),
    )
    monkeypatch.setattr(
        service, "reconcile_pending_cdms_dept_actions",
        lambda *args: {"reconciled": 0, "unresolved": 1},
    )
    r_pend = service.sync_cdms_user_depts_daily(run_id="R-PEND", db=MagicMock())
    assert r_pend["status"] == "misconfigured"
    adapter2.apply_user_dept_changes.assert_not_called()


def test_reconcile_pending_cdms_dept_actions_closes_proven_rows(write_config, monkeypatch):
    from types import SimpleNamespace

    fp_emp = service.compute_account_fingerprint("E1", "CDMS", settings.identity_hmac_key_ref)
    val_auth = service._cdms_dept_value_fingerprint("E1", "auth_dept", "D1")
    val_foffn = service._cdms_dept_value_fingerprint("E1", "foffn_dept", "D1")
    rows = [
        SimpleNamespace(
            account_fingerprint=fp_emp, action_type="cdms_auth_dept_add",
            params_summary={"value_fingerprint": val_auth},
        ),
        SimpleNamespace(
            account_fingerprint=fp_emp, action_type="cdms_foffn_dept_add",
            params_summary={"value_fingerprint": val_foffn},
        ),
    ]
    db = MagicMock()
    db.scalars.return_value.all.return_value = rows
    finished = []
    monkeypatch.setattr(
        service, "finish_action",
        lambda _db, row, **kw: finished.append((row.action_type, kw.get("status"))),
    )
    res = service.reconcile_pending_cdms_dept_actions(
        db, _expected({"E1": ["D1"]}), {"E1": {"D1"}}, {"E1": {"D1"}},
    )
    assert res == {"reconciled": 2, "unresolved": 0}
    assert finished == [
        ("cdms_auth_dept_add", "executed"),
        ("cdms_foffn_dept_add", "executed"),
    ]


# ---------------------------------------------------------------------------
# fetch_dept_sync_snapshot fail-closed row cap
# ---------------------------------------------------------------------------


def test_fetch_dept_sync_snapshot_row_limit_fail_closed():
    adapter, _ = _make_adapter([FakeResultSet(rows=[("E1",), ("E2",)])])
    with pytest.raises(RuntimeError, match="target_row_limit_exceeded"):
        adapter.fetch_dept_sync_snapshot(max_rows=2)


def test_fetch_dept_sync_snapshot_parses_target_sets():
    adapter, _ = _make_adapter([
        FakeResultSet(rows=[("E1",), ("  ")]),
        FakeResultSet(rows=[("E1", "D1"), ("E1", "D1"), (None, "D2")]),
        FakeResultSet(rows=[("E1", "D1")]),
        FakeResultSet(rows=[("D1", "I"), ("D2", None)]),
    ])
    snapshot = adapter.fetch_dept_sync_snapshot(max_rows=10)
    assert snapshot["target_users"] == {"E1"}
    assert snapshot["target_auth_depts"] == {"E1": {"D1"}}
    assert snapshot["target_foffn_depts"] == {"E1": {"D1"}}
    assert snapshot["target_toffim"] == {"D1": "I", "D2": "I"}
    assert snapshot["counts"]["target_users"] == 2

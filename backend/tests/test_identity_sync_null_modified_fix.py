"""Pure-logic regression tests for NULL MODIFIEDTIME candidate selection, monotonic watermark, and CDMS orphan auth guard."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.identity import IdentityPerson, IdentityPersonDepartment, IdentityPersonSource
from app.models.identity_sync import (
    IdentityAccountStateDecision,
    IdentityManagedRelation,
    IdentityProtectedAccount,
    IdentitySyncWatermark,
)
from app.services.cdms_identity_adapter import CDMS_BASE_AUTH, CdmsIdentityAdapter
from app.services.identity_hmac import reset_key_cache
from app.services.identity_sync_parts.candidates import (
    select_deactivate_candidates,
    select_nightly_candidates,
)
from app.services.identity_watermark import Watermark, advance_watermark, get_watermark


@pytest.fixture
def mem_db(monkeypatch):
    """Isolated in-memory SQLite session with schema_translate_map={'asset': None}."""
    monkeypatch.setenv("TEST_HMAC_KEY", "unit-test-hmac-key-not-prod")
    monkeypatch.setattr(settings, "identity_hmac_key_ref", "env:TEST_HMAC_KEY")
    monkeypatch.setattr(settings, "identity_dual_source_enforce", False)
    monkeypatch.setattr(settings, "identity_sync_lookback_hours", 24)
    reset_key_cache()

    engine = create_engine("sqlite:///:memory:", execution_options={"schema_translate_map": {"asset": None}})
    tables = [
        IdentityPerson.__table__,
        IdentityPersonSource.__table__,
        IdentityPersonDepartment.__table__,
        IdentitySyncWatermark.__table__,
        IdentityProtectedAccount.__table__,
        IdentityManagedRelation.__table__,
        IdentityAccountStateDecision.__table__,
    ]
    for tbl in tables:
        tbl.create(bind=engine, checkfirst=True)

    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()
        reset_key_cache()


def _seed_watermark(db, ts: datetime) -> None:
    db.add(IdentitySyncWatermark(
        source_code="HIS",
        watermark_key="main_account_sync",
        last_create_date=ts,
        last_emp_no="000000",
        watermark_status="committed",
    ))


def _seed_person(
    db,
    emp_no: str,
    *,
    status: str = "active",
    cls: str = "doctor",
    dept: str = "040430",
    staff_create: datetime | None = None,
    emp_created: str | None = None,
    emp_modified: str | None = None,
) -> None:
    db.add(IdentityPerson(
        person_code=emp_no,
        person_name_cn="测试*",
        dept_code=dept,
        classification=cls,
        employment_status=status,
        source_create_date=staff_create,
        conflict_flag=None,
    ))
    db.add(IdentityPersonDepartment(
        person_code=emp_no,
        dept_code=dept,
        source_table="FXHIS.SYS_EMPLOYEE",
        is_primary=True,
    ))
    db.add(IdentityPersonSource(
        person_code=emp_no,
        source_system="HIS",
        source_code="his_source_10_10_10_15",
        source_table="FXHIS.SYS_EMPLOYEE",
        source_person_id=emp_no,
        source_status=status,
        raw_data={
            "EMPLCODE": emp_no,
            "CREATEDTIME": emp_created,
            "MODIFIEDTIME": emp_modified,
        },
    ))


def test_select_nightly_candidates_includes_null_modifiedtime_via_createdtime(mem_db) -> None:
    """New hire with MODIFIEDTIME=None and CREATEDTIME > window_start is selected even when peers have MODIFIEDTIME."""
    _seed_watermark(mem_db, datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc))
    # Another employee with non-null MODIFIEDTIME after window_start (previously caused NULL rows to be dropped)
    _seed_person(
        mem_db,
        "002037",
        staff_create=datetime(2026, 8, 1, tzinfo=timezone.utc),
        emp_created="2026-08-01T08:00:00+08:00",
        emp_modified="2026-12-12T09:00:00+08:00",
    )
    # New hire with MODIFIEDTIME=None but CREATEDTIME > window_start
    _seed_person(
        mem_db,
        "004099",
        staff_create=datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc),
        emp_created="2026-12-12T10:00:00+08:00",
        emp_modified=None,
    )
    mem_db.commit()

    codes = {c["emp_no"] for c in select_nightly_candidates(mem_db)}
    assert "002037" in codes
    assert "004099" in codes


def test_select_nightly_candidates_includes_null_modifiedtime_via_staff_create_date(mem_db) -> None:
    """Reproduces 003970: MODIFIEDTIME=None, old CREATEDTIME, but COMM.STAFF_DICT.CREATE_DATE > window_start."""
    _seed_watermark(mem_db, datetime(2026, 12, 4, 2, 0, tzinfo=timezone.utc))
    _seed_person(
        mem_db,
        "002037",
        staff_create=datetime(2026, 8, 1, tzinfo=timezone.utc),
        emp_created="2026-08-01T08:00:00+08:00",
        emp_modified="2026-12-04T15:00:00+08:00",
    )
    _seed_person(
        mem_db,
        "003970",
        staff_create=datetime(2026, 12, 4, 17, 24, 9, tzinfo=timezone.utc),
        emp_created="2026-10-06T20:24:44+08:00",
        emp_modified=None,
    )
    mem_db.commit()

    codes = {c["emp_no"] for c in select_nightly_candidates(mem_db)}
    assert "003970" in codes


def test_select_nightly_candidates_includes_staff_dict_only_person(mem_db) -> None:
    """Codex P1: person present in STAFF_DICT (source_create_date > watermark) before SYS_EMPLOYEE arrives is included."""
    _seed_watermark(mem_db, datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc))
    _seed_person(
        mem_db,
        "002037",
        staff_create=datetime(2026, 8, 1, tzinfo=timezone.utc),
        emp_created="2026-08-01T08:00:00+08:00",
        emp_modified="2026-12-12T09:00:00+08:00",
    )
    # STAFF_DICT-only person (no FXHIS.SYS_EMPLOYEE IdentityPersonSource row yet)
    mem_db.add(IdentityPerson(
        person_code="004100",
        person_name_cn="王*",
        dept_code="040468",
        classification="doctor",
        employment_status="active",
        source_create_date=datetime(2026, 12, 12, 11, 0, tzinfo=timezone.utc),
        conflict_flag=None,
    ))
    mem_db.add(IdentityPersonDepartment(
        person_code="004100",
        dept_code="040468",
        source_table="COMM.STAFF_DICT",
        is_primary=True,
    ))
    mem_db.commit()

    codes = {c["emp_no"] for c in select_nightly_candidates(mem_db)}
    assert "004100" in codes


def test_select_deactivate_candidates_ignores_null_modifiedtime_inactive_person(mem_db) -> None:
    """Deactivate stream must stay strictly on MODIFIEDTIME so NULL-MODIFIEDTIME inactive rows never trip max_deactivate."""
    _seed_watermark(mem_db, datetime(2026, 12, 4, 2, 0, tzinfo=timezone.utc))
    _seed_person(
        mem_db,
        "009001",
        status="inactive",
        staff_create=datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc),
        emp_created="2026-12-04T18:00:00+08:00",
        emp_modified=None,
    )
    _seed_person(
        mem_db,
        "009002",
        status="inactive",
        staff_create=datetime(2026, 8, 1, tzinfo=timezone.utc),
        emp_created="2026-08-01T08:00:00+08:00",
        emp_modified="2026-12-04T19:00:00+08:00",
    )
    mem_db.commit()

    deact_codes = {c["emp_no"] for c in select_deactivate_candidates(mem_db)}
    assert "009001" not in deact_codes
    assert "009002" in deact_codes


def test_advance_watermark_is_monotonic(mem_db) -> None:
    """Lookback-window candidate older than committed watermark must not move the cursor backwards."""
    cur_ts = datetime(2026, 12, 11, 18, 24, 43, tzinfo=timezone.utc)
    older_ts = datetime(2026, 12, 11, 10, 0, 0, tzinfo=timezone.utc)
    newer_ts = datetime(2026, 12, 12, 9, 0, 0, tzinfo=timezone.utc)
    _seed_watermark(mem_db, cur_ts)
    mem_db.commit()

    advance_watermark(
        mem_db,
        source_code="HIS",
        watermark_key="main_account_sync",
        candidate=Watermark(older_ts, "old_key"),
        run_id="RUN-1",
        success=True,
    )
    wm = get_watermark(mem_db, source_code="HIS", watermark_key="main_account_sync")
    assert wm.create_date == cur_ts
    assert wm.employee_key == "000000"

    advance_watermark(
        mem_db,
        source_code="HIS",
        watermark_key="main_account_sync",
        candidate=Watermark(newer_ts, "new_key"),
        run_id="RUN-2",
        success=True,
    )
    wm2 = get_watermark(mem_db, source_code="HIS", watermark_key="main_account_sync")
    assert wm2.create_date == newer_ts
    assert wm2.employee_key == "new_key"


class _FakeCursor:
    def __init__(self, existing_auth_rows: list[tuple[Any, ...]]) -> None:
        self.auth_rows = list(existing_auth_rows)
        self.emp_inserted = False
        self.executed: list[tuple[str, dict[str, Any]]] = []
        self.rowcount = 1
        self._last_sql = ""

    def execute(self, sql: str, params: dict[str, Any] | None = None) -> None:
        self._last_sql = sql
        p = dict(params or {})
        self.executed.append((sql, p))
        up = sql.upper()
        if "INSERT INTO CDMS.T_MSS_EMP_DICT" in up:
            self.emp_inserted = True
        elif "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in up:
            self.auth_rows.append((p.get("fid_pk"), p.get("emp_no"), p.get("operator"), None, p.get("ftype"), p.get("fvalue"), p.get("ftype2"), "0"))

    def fetchone(self):
        up = self._last_sql.upper()
        if "COUNT(*)" in up:
            return (0,)
        if "FROM CDMS.TOFFIM" in up:
            return ("I",)
        if "FROM CDMS.T_MSS_EMP_DICT" in up:
            return ("003970", "刘*", "040430", "2", 0, "0", "A00001") if self.emp_inserted else None
        return None

    def fetchall(self):
        if "FROM CDMS.T_MSS_AUTHMAPPING" in self._last_sql.upper():
            return list(self.auth_rows)
        return []

    def close(self) -> None:
        pass


class _FakeConn:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor
        self.committed = False
        self.rolled_back = False

    def cursor(self) -> _FakeCursor:
        return self._cursor

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


def _make_adapter_with_cursor(cursor: _FakeCursor) -> tuple[CdmsIdentityAdapter, _FakeConn]:
    adapter = CdmsIdentityAdapter(
        credential_ref="dummy",
        cdms_host="127.0.0.1",
        cdms_port=1521,
        cdms_service="orcl",
        jump_host="",
        jump_port=22,
        jump_user="",
        jump_key=None,
        oracle_client_lib="/opt/oracle",
    )
    conn = _FakeConn(cursor)
    adapter._conn = conn
    return adapter, conn


def test_cdms_create_account_skips_expected_existing_authmapping() -> None:
    """When orphan ('2', '040468') is within expected dept_codes, skip duplicate INSERT cleanly."""
    orphan_040468 = ("PK001", "003970", "admin", None, "2", "040468", "2", "0")
    cur = _FakeCursor(existing_auth_rows=[orphan_040468])
    adapter, conn = _make_adapter_with_cursor(cur)

    res = adapter.apply_single_user(
        emp_no="003970",
        person_name="刘*",
        dept_code="040430",
        classification="doctor",
        dept_codes=["040430", "040468", "040469"],
        role_mapping={"role_code": "904"},
        fpwd_template="DUMMY_HASH",
    )
    assert res["status"] == "success"
    assert conn.committed is True
    dept_inserts = [
        p["fvalue"]
        for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql and p.get("ftype") == "2"
    ]
    assert dept_inserts == ["040430", "040469"]
    assert any(
        a.get("action") == "skip_existing" and a.get("ftype") == "2" and a.get("fvalue") == "040468"
        for a in res["actions"]
    )
    base_inserts = [
        (p["ftype"], p["fvalue"])
        for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql and p.get("ftype") in {"3", "5", "10"}
    ]
    assert len(base_inserts) == len(CDMS_BASE_AUTH)


def test_cdms_create_account_aborts_on_unexpected_orphan_authmapping() -> None:
    """Fail-closed: abort before ANY INSERT if T_MSS_AUTHMAPPING has unexpected orphan rows (003970/000380/9302)."""
    # Case 1: 003970 has orphan ('2', '040468') when only ['040430'] is approved
    cur1 = _FakeCursor(existing_auth_rows=[("PK001", "003970", "admin", None, "2", "040468", "2", "0")])
    adapter1, conn1 = _make_adapter_with_cursor(cur1)
    with pytest.raises(ValueError, match="unexpected existing T_MSS_AUTHMAPPING"):
        adapter1.apply_single_user(
            emp_no="003970",
            person_name="刘*",
            dept_code="040430",
            classification="doctor",
            dept_codes=["040430"],
            role_mapping={"role_code": "904"},
            fpwd_template="DUMMY_HASH",
        )
    assert not any("INSERT " in sql.upper() for sql, _ in cur1.executed)
    assert conn1.committed is False

    # Case 2: 000380/9302 (active doctors) hold stale nurse role ('0', nurse_role)
    # even alongside benign ('10', '0') and ignored FTYPE='8' rows -> MUST remain fail-closed.
    nurse_role = "e09c6b5410ed4eefbb5bb57cea51ab0a"
    doctor_role = "a1c9192fbe31423fab2dce6f81791b88"
    cur2 = _FakeCursor(
        existing_auth_rows=[
            ("PK002", "000380", "admin", None, "0", nurse_role, "0", "0"),
            ("PK003", "000380", "admin", None, "10", "0", "10", "0"),
            ("PK004", "000380", "admin", None, "8", "030122", "8", "0"),
        ]
    )
    adapter2, conn2 = _make_adapter_with_cursor(cur2)
    with pytest.raises(ValueError, match="unexpected existing T_MSS_AUTHMAPPING"):
        adapter2.apply_single_user(
            emp_no="000380",
            person_name="张*",
            dept_code="0309",
            classification="doctor",
            dept_codes=["0309"],
            role_mapping={"role_code": doctor_role},
            fpwd_template="DUMMY_HASH",
        )
    assert not any("INSERT " in sql.upper() for sql, _ in cur2.executed)
    assert conn2.committed is False
    assert conn2.rolled_back is True

    # Case 3: unexpected non-legacy FTYPE='10' value ('10', '2') MUST still fail-closed.
    cur3 = _FakeCursor(existing_auth_rows=[("PK005", "9302", "admin", None, "10", "2", "10", "0")])
    adapter3, conn3 = _make_adapter_with_cursor(cur3)
    with pytest.raises(ValueError, match="unexpected existing T_MSS_AUTHMAPPING"):
        adapter3.apply_single_user(
            emp_no="9302",
            person_name="李*",
            dept_code="0309",
            classification="doctor",
            dept_codes=["0309"],
            role_mapping={"role_code": doctor_role},
            fpwd_template="DUMMY_HASH",
        )
    assert not any("INSERT " in sql.upper() for sql, _ in cur3.executed)
    assert conn3.committed is False


def test_cdms_create_account_allows_legacy_ftype10_zero_and_inserts_ftype10_one() -> None:
    """001019 regression: benign legacy ('10','0') passes precheck; step (e) inserts ('10','1') without DELETE."""
    nurse_role = "e09c6b5410ed4eefbb5bb57cea51ab0a"
    cur = _FakeCursor(
        existing_auth_rows=[
            ("PK1", "001019", "admin", None, "0", nurse_role, "0", "0"),
            ("PK2", "001019", "admin", None, "2", "020303H", "2", "0"),
            ("PK3", "001019", "admin", None, "3", "100005", "3", "0"),
            ("PK4", "001019", "admin", None, "5", "A00001", "5", "0"),
            ("PK5", "001019", "admin", None, "10", "0", "10", "0"),
        ]
    )
    adapter, conn = _make_adapter_with_cursor(cur)

    res = adapter.apply_single_user(
        emp_no="001019",
        person_name="王*",
        dept_code="020303H",
        classification="nurse",
        dept_codes=["020303H"],
        role_mapping={"role_code": nurse_role},
        fpwd_template="DUMMY_HASH",
    )
    assert res["status"] == "success"
    assert conn.committed is True
    assert not any("DELETE " in sql.upper() for sql, _ in cur.executed)
    inserted_auth = [
        (p["ftype"], p["fvalue"])
        for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql.upper()
    ]
    assert inserted_auth == [("10", "1")]
    auth_pairs = {(r[4], r[5]) for r in cur.auth_rows}
    assert ("10", "0") in auth_pairs
    assert ("10", "1") in auth_pairs


def test_cdms_create_account_ignores_forbidden_ftypes_in_orphan_precheck() -> None:
    """002779 regression: existing FTYPE='8'/'32' rows do not abort create_account and are never written/deleted."""
    doctor_role = "a1c9192fbe31423fab2dce6f81791b88"
    cur = _FakeCursor(
        existing_auth_rows=[
            ("PK1", "002779", "admin", None, "8", "030122", "8", "0"),
            ("PK2", "002779", "admin", None, "8", "031101", "8", "0"),
            ("PK3", "002779", "admin", None, "32", "LOG_FLAG", "32", "0"),
        ]
    )
    adapter, conn = _make_adapter_with_cursor(cur)

    res = adapter.apply_single_user(
        emp_no="002779",
        person_name="赵*",
        dept_code="030122",
        classification="doctor",
        dept_codes=["030122"],
        role_mapping={"role_code": doctor_role},
        fpwd_template="DUMMY_HASH",
    )
    assert res["status"] == "success"
    assert conn.committed is True
    assert not any("DELETE " in sql.upper() for sql, _ in cur.executed)
    inserted_auth = [
        (p["ftype"], p["fvalue"])
        for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql.upper()
    ]
    assert all(ftype not in {"8", "32"} for ftype, _ in inserted_auth)
    assert set(inserted_auth) == {
        ("0", doctor_role),
        ("2", "030122"),
        ("3", "100005"),
        ("5", "A00001"),
        ("10", "1"),
    }
    # Existing FTYPE='8'/'32' rows remain untouched in cur.auth_rows
    remaining_forbidden = {(r[4], r[5]) for r in cur.auth_rows if r[4] in {"8", "32"}}
    assert remaining_forbidden == {("8", "030122"), ("8", "031101"), ("32", "LOG_FLAG")}


class _FakeAlignCursor(_FakeCursor):
    def __init__(self, existing_auth_rows: list[tuple[Any, ...]], existing_foffns: set[str] | None = None) -> None:
        super().__init__(existing_auth_rows)
        self.foffns: set[str] = set(existing_foffns or set())
        self._last_params: dict[str, Any] = {}

    def execute(self, sql: str, params: dict[str, Any] | None = None) -> None:
        self._last_params = dict(params or {})
        super().execute(sql, params)
        up = sql.upper()
        if "INSERT INTO CDMS.T_MSS_HOSPITALFOFFN" in up:
            dept = self._last_params.get("dept") or self._last_params.get("foffin")
            if dept:
                self.foffns.add(str(dept))

    def fetchone(self):
        up = self._last_sql.upper()
        if "COUNT(*)" in up and "T_MSS_EMP_DICT" in up:
            return (1,)
        if "COUNT(*)" in up and "T_MSS_HOSPITALFOFFN" in up:
            dept = self._last_params.get("dept")
            if dept is not None:
                return (1 if str(dept) in self.foffns else 0,)
            return (len(self.foffns),)
        return super().fetchone()


def test_align_existing_user_never_adds_second_role_when_other_role_exists() -> None:
    """000183 regression: existing 科主任质控角色 must NOT get 医疗质控角色 appended."""
    chief_role = "4b814c646d244a2885d073130491e3f6"
    doctor_role = "a1c9192fbe31423fab2dce6f81791b88"
    cur = _FakeAlignCursor(
        existing_auth_rows=[
            ("PK1", "000183", "admin", None, "0", chief_role, "0", "0"),
            ("PK2", "000183", "admin", None, "2", "040458", "2", "0"),
            ("PK3", "000183", "admin", None, "3", "100005", "3", "0"),
            ("PK4", "000183", "admin", None, "5", "A00001", "5", "0"),
            ("PK5", "000183", "admin", None, "10", "1", "10", "0"),
        ],
        existing_foffns={"040458"},
    )
    adapter, conn = _make_adapter_with_cursor(cur)
    res = adapter.align_existing_user(
        emp_no="000183",
        dept_code="040458",
        dept_codes=["040458", "040459"],
        role_mapping={"role_code": doctor_role},
    )
    assert res["status"] == "success"
    assert conn.committed is True
    role_inserts = [
        p for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql.upper() and p.get("ftype") == "0"
    ]
    assert role_inserts == []
    assert any(a.get("action") == "skip_existing_role" and a.get("ftype") == "0" for a in res["actions"])
    dept_inserts = [
        p["fvalue"] for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql.upper() and p.get("ftype") == "2"
    ]
    assert dept_inserts == ["040459"]
    assert "040459" in cur.foffns


def test_align_existing_user_skips_when_same_role_already_exists() -> None:
    doctor_role = "a1c9192fbe31423fab2dce6f81791b88"
    cur = _FakeAlignCursor(
        existing_auth_rows=[
            ("PK1", "003970", "admin", None, "0", doctor_role, "0", "0"),
            ("PK2", "003970", "admin", None, "2", "040430", "2", "0"),
            ("PK3", "003970", "admin", None, "3", "100005", "3", "0"),
            ("PK4", "003970", "admin", None, "5", "A00001", "5", "0"),
            ("PK5", "003970", "admin", None, "10", "1", "10", "0"),
        ],
        existing_foffns={"040430"},
    )
    adapter, conn = _make_adapter_with_cursor(cur)
    res = adapter.align_existing_user(
        emp_no="003970",
        dept_code="040430",
        dept_codes=["040430"],
        role_mapping={"role_code": doctor_role},
    )
    assert res["status"] == "success"
    assert conn.committed is True
    role_inserts = [
        p for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql.upper() and p.get("ftype") == "0"
    ]
    assert role_inserts == []


def test_align_existing_user_grants_default_role_when_no_role_exists() -> None:
    doctor_role = "a1c9192fbe31423fab2dce6f81791b88"
    cur = _FakeAlignCursor(
        existing_auth_rows=[
            ("PK2", "009999", "admin", None, "2", "040430", "2", "0"),
        ],
        existing_foffns={"040430"},
    )
    adapter, conn = _make_adapter_with_cursor(cur)
    res = adapter.align_existing_user(
        emp_no="009999",
        dept_code="040430",
        dept_codes=["040430"],
        role_mapping={"role_code": doctor_role},
    )
    assert res["status"] == "success"
    assert conn.committed is True
    role_inserts = [
        p["fvalue"] for sql, p in cur.executed
        if "INSERT INTO CDMS.T_MSS_AUTHMAPPING" in sql.upper() and p.get("ftype") == "0"
    ]
    assert role_inserts == [doctor_role]


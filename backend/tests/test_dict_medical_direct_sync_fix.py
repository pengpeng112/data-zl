# -*- coding: utf-8 -*-
"""Pure-logic regression tests for direct medical dict sync fixes (r224f).

Covers:
1. Hospital extension diagnosis codes using national_name in jhemr.diagnosis_dict
   while preserving local_code/local_name in jhdict_icd_vs_clinic and
   diagnosis_contrast_dict.
2. _run_target_transaction with jhemr.diagnosis_dict no_op + max_plus_one_locked
   serial allocation + contrast insert.
3. Fail-closed default when jhemr_serial_strategy == 'disabled' and no sequence.
4. Direct auto-approve & enqueue in upsert_mapping_row and create_plan when
   dict_medical_auto_approve_enabled is True vs draft when False.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.api.v1 import dict_medical_api, dict_medical_push_api
from app.core.config import settings
from app.services import dict_sync_executor
from app.services.medical_code_push import (
    build_jhemr_diagnosis_contrast_insert,
    build_jhemr_diagnosis_dict_insert,
    build_jhemr_jhdict_icd_insert,
)


def _sample_extension_row() -> dict:
    return {
        "local_code": "Z98.800x9051",
        "local_name": "十二指肠支架置入术后",
        "dict_attribute": "院内扩展",
        "national_code": "Z98.800x905",
        "national_name": "十二直肠支架置入术后",
        "insurance_code": "Z98.800x905",
        "insurance_name": "十二直肠支架置入术后",
        "is_grey_insurance": False,
        "ybhm_to_write": None,
        "write_contrast": True,
        "mtb_code": "",
        "mtb_name": "",
        "icd_lr_code": "",
        "icd_lr_name": "",
        "infectious_name": "",
        "operation_level": "",
        "operation_category": "",
        "level4_flag": "",
        "mini_flag": "",
        "limit_flag": "",
    }


def test_jhemr_diagnosis_dict_uses_national_name_for_hospital_extension():
    row = _sample_extension_row()
    dict_act = build_jhemr_diagnosis_dict_insert(row, "49557032X").to_dict()
    assert dict_act["params"]["diagnosis_code"] == "Z98.800x905"
    assert dict_act["params"]["diagnosis_name"] == "十二直肠支架置入术后"
    assert dict_act["params"]["input_code"] == "SEZCZJZRSH"
    assert dict_act["params"]["pym"] == "SEZCZJZRSH"

    jhdict_act = build_jhemr_jhdict_icd_insert(row, "49557032X", serial_no=None).to_dict()
    assert jhdict_act["params"]["diagnosis_code"] == "Z98.800x9051"
    assert jhdict_act["params"]["clinic_name"] == "十二指肠支架置入术后"
    assert jhdict_act["params"]["diagnosis_desc"] == "十二指肠支架置入术后"

    contrast_act = build_jhemr_diagnosis_contrast_insert(row)
    assert contrast_act is not None
    c_dict = contrast_act.to_dict()
    assert c_dict["params"]["diagnosis_code"] == "Z98.800x9051"
    assert c_dict["params"]["diagnosis_name"] == "十二指肠支架置入术后"
    assert c_dict["params"]["std_code"] == "Z98.800x905"


def test_jhemr_diagnosis_dict_keeps_local_name_for_standard_code():
    row = _sample_extension_row()
    row["local_code"] = "Z98.800x905"
    row["local_name"] = "十二指肠支架置入术后"
    row["national_code"] = "Z98.800x905"
    row["national_name"] = "十二直肠支架置入术后"
    dict_act = build_jhemr_diagnosis_dict_insert(row, "49557032X").to_dict()
    assert dict_act["params"]["diagnosis_code"] == "Z98.800x905"
    assert dict_act["params"]["diagnosis_name"] == "十二指肠支架置入术后"


class _FakePgCursor:
    def __init__(self, executed: list[tuple[str, object]]):
        self._executed = executed
        self._rows: list[tuple] = []
        self.description: list[tuple] = []
        self.rowcount: int = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params=None):
        self._executed.append((sql, params))
        sql_up = " ".join(sql.split()).upper()
        if sql_up.startswith("SELECT") and "FROM JHEMR.DIAGNOSIS_DICT" in sql_up:
            self.description = [("f0",), ("stopped",)]
            self._rows = [("十二直肠支架置入术后", 0)]
            self.rowcount = 1
        elif sql_up.startswith("SELECT") and "FROM JHEMR.JHDICT_ICD_VS_CLINIC" in sql_up and "MAX(SERIAL_NO)" in sql_up:
            self.description = [("next_serial",)]
            self._rows = [(101268,)]
            self.rowcount = 1
        elif sql_up.startswith("SELECT") and "FROM JHEMR.JHDICT_ICD_VS_CLINIC" in sql_up:
            self.description = [("f0",)]
            self._rows = []
            self.rowcount = 0
        elif sql_up.startswith("SELECT") and "FROM JHEMR.DIAGNOSIS_CONTRAST_DICT" in sql_up:
            self.description = [("f0",)]
            self._rows = []
            self.rowcount = 0
        elif sql_up.startswith("LOCK TABLE"):
            self._rows = []
            self.rowcount = 0
        elif sql_up.startswith("INSERT INTO"):
            self._rows = []
            self.rowcount = 1

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _FakePgConn:
    def __init__(self):
        self.executed: list[tuple[str, object]] = []

    def cursor(self):
        return _FakePgCursor(self.executed)


def test_run_target_transaction_jhemr_extension_noop_and_locked_max(monkeypatch):
    monkeypatch.setattr(settings, "jhemr_serial_whitelisted_sequence", "")
    monkeypatch.setattr(settings, "jhemr_serial_strategy", "max_plus_one_locked")

    row = _sample_extension_row()
    actions = [
        build_jhemr_diagnosis_dict_insert(row, "49557032X").to_dict(),
        build_jhemr_jhdict_icd_insert(row, "49557032X", serial_no=None).to_dict(),
        build_jhemr_diagnosis_contrast_insert(row).to_dict(),
    ]
    conn = _FakePgConn()
    row_counts: dict[str, int] = {}
    outcomes: dict[str, str] = {}

    dict_sync_executor._run_target_transaction(
        conn, "postgresql", actions, row_counts=row_counts, outcomes=outcomes
    )

    assert outcomes[actions[0]["action_id"]] == "no_op"
    assert row_counts[actions[0]["action_id"]] == 0
    assert outcomes[actions[1]["action_id"]] == "inserted"
    assert row_counts[actions[1]["action_id"]] == 1
    assert outcomes[actions[2]["action_id"]] == "inserted"
    assert row_counts[actions[2]["action_id"]] == 1

    lock_sqls = [s for s, _ in conn.executed if "LOCK TABLE jhemr.jhdict_icd_vs_clinic IN EXCLUSIVE MODE" in s]
    assert len(lock_sqls) == 1
    jhdict_inserts = [p for s, p in conn.executed if "INSERT INTO jhemr.jhdict_icd_vs_clinic" in s]
    assert len(jhdict_inserts) == 1
    assert jhdict_inserts[0]["serial_no"] == 101268
    assert jhdict_inserts[0]["diagnosis_code"] == "Z98.800x9051"


def test_run_target_transaction_serial_strategy_disabled_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "jhemr_serial_whitelisted_sequence", "")
    monkeypatch.setattr(settings, "jhemr_serial_strategy", "disabled")

    row = _sample_extension_row()
    actions = [build_jhemr_jhdict_icd_insert(row, "49557032X", serial_no=None).to_dict()]
    conn = _FakePgConn()

    with pytest.raises(HTTPException) as exc:
        dict_sync_executor._run_target_transaction(
            conn, "postgresql", actions, row_counts={}, outcomes={}
        )
    assert exc.value.status_code == 400
    assert "no DBA-whitelisted sequence" in str(exc.value.detail)


def test_create_plan_auto_approves_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "dict_medical_push_enabled", True)
    monkeypatch.setattr(settings, "dict_medical_auto_approve_enabled", True)

    fake_plan = SimpleNamespace(id=77)
    approve_calls: list[dict] = []

    monkeypatch.setattr(dict_medical_push_api, "create_push_plan", lambda db, **kw: fake_plan)
    monkeypatch.setattr(
        dict_medical_push_api,
        "approve_plan",
        lambda db, plan_id, approved_by, note=None: approve_calls.append(
            {"plan_id": plan_id, "approved_by": approved_by, "note": note}
        ) or fake_plan,
    )
    monkeypatch.setattr(
        dict_medical_push_api,
        "get_plan_summary",
        lambda db, plan_id: {"id": plan_id, "status": "approved", "execution_status": "queued"},
    )

    req = dict_medical_push_api.CreatePlanRequest(
        category_code="diagnosis",
        target_systems=["HIS_SOURCE", "JHEMR_VASTBASE"],
        item_codes=["Z98.800x9051"],
        action_type="insert",
    )
    resp = dict_medical_push_api.create_plan(req, db=MagicMock(), user="platform-admin")
    assert resp.data["status"] == "approved"
    assert resp.data["execution_status"] == "queued"
    assert len(approve_calls) == 1
    assert approve_calls[0]["plan_id"] == 77
    assert approve_calls[0]["approved_by"] == "dict-auto-approver"


def test_create_plan_stays_draft_when_auto_approve_disabled(monkeypatch):
    monkeypatch.setattr(settings, "dict_medical_push_enabled", True)
    monkeypatch.setattr(settings, "dict_medical_auto_approve_enabled", False)

    fake_plan = SimpleNamespace(id=78)
    approve_calls: list[dict] = []

    monkeypatch.setattr(dict_medical_push_api, "create_push_plan", lambda db, **kw: fake_plan)
    monkeypatch.setattr(
        dict_medical_push_api,
        "approve_plan",
        lambda db, plan_id, approved_by, note=None: approve_calls.append({"plan_id": plan_id}) or fake_plan,
    )
    monkeypatch.setattr(
        dict_medical_push_api,
        "get_plan_summary",
        lambda db, plan_id: {"id": plan_id, "status": "draft", "execution_status": "draft"},
    )

    req = dict_medical_push_api.CreatePlanRequest(
        category_code="diagnosis",
        target_systems=["HIS_SOURCE", "JHEMR_VASTBASE"],
        item_codes=["Z98.800x9051"],
        action_type="insert",
    )
    resp = dict_medical_push_api.create_plan(req, db=MagicMock(), user="platform-admin")
    assert resp.data["status"] == "draft"
    assert approve_calls == []


def test_upsert_mapping_row_auto_approves_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "dict_medical_push_enabled", True)
    monkeypatch.setattr(settings, "dict_medical_auto_approve_enabled", True)

    fake_plan = SimpleNamespace(id=88)
    approve_calls: list[dict] = []
    db = MagicMock()
    db.scalar.return_value = None

    monkeypatch.setattr(dict_medical_api, "get_current_user", lambda req: "platform-admin")
    monkeypatch.setattr("app.services.dict_medical_push.create_push_plan", lambda db, **kw: fake_plan)
    monkeypatch.setattr(
        "app.services.dict_medical_push.approve_plan",
        lambda db, plan_id, approved_by, note=None: approve_calls.append(
            {"plan_id": plan_id, "approved_by": approved_by, "note": note}
        ) or fake_plan,
    )

    req = dict_medical_api.MappingRowUpsert(
        category_code="diagnosis",
        local_code="Z98.800x9051",
        local_name="十二指肠支架置入术后",
        dict_attribute="院内扩展",
        national_clinical_code="Z98.800x905",
        national_clinical_name="十二直肠支架置入术后",
        insurance_code="Z98.800x905",
        insurance_name="十二直肠支架置入术后",
        status="active",
    )
    resp = dict_medical_api.upsert_mapping_row(req, request=MagicMock(), db=db)
    assert resp.data["auto_sync"] == "queued"
    assert resp.data["plan_id"] == 88
    assert len(approve_calls) == 1
    assert approve_calls[0]["approved_by"] == "dict-auto-approver"


def test_open_write_connection_vastbase_omits_pg_lock_timeout(monkeypatch):
    import psycopg
    from app.services import medical_code_push

    captured: list[dict] = []

    def fake_connect(**kwargs):
        captured.append(kwargs)
        return MagicMock()

    monkeypatch.setattr(medical_code_push, "resolve", lambda ref: ("xtwh", "dummy"))
    monkeypatch.setattr(psycopg, "connect", fake_connect)

    vb_src = SimpleNamespace(
        source_code="jhemr_vastbase_test",
        db_type="vastbase",
        write_policy="medical_dict_push",
        write_credential_ref="file:///dummy",
        target_host="10.10.8.177",
        host_masked=None,
        port=5432,
        service_name=None,
        database_name="jhemr",
    )
    _, dialect_vb = medical_code_push._open_write_connection(vb_src)
    assert dialect_vb == "postgresql"
    assert captured[-1]["options"] == "-c statement_timeout=60000"
    assert "lock_timeout" not in captured[-1]["options"]

    pg_src = SimpleNamespace(**{**vb_src.__dict__, "db_type": "postgresql"})
    _, dialect_pg = medical_code_push._open_write_connection(pg_src)
    assert dialect_pg == "postgresql"
    assert captured[-1]["options"] == "-c statement_timeout=60000 -c lock_timeout=15000"


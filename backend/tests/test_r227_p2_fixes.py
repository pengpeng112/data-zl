"""Regression tests for DEF-225-T3-01 (empty due_at) and DEF-225-T4-02 (must_change_password gate)."""

from __future__ import annotations

import secrets
from datetime import date

from fastapi.testclient import TestClient

from app.api.v1.quality_issues import IssueCreateRequest, TransitionRequest
from app.core.db import SessionLocal
from app.main import app
from app.models.governance_base import AssetRole, AssetUserRole
from app.services import auth_service


def _make_password() -> str:
    return f"Tp{secrets.token_hex(4)}!A1x"


def test_issue_request_validators_normalize_empty_due_at():
    req = IssueCreateRequest(title="测试空截止日期", due_at="")  # type: ignore[arg-type]
    assert req.due_at is None
    req_ws = IssueCreateRequest(title="测试空白截止日期", due_at="   ")  # type: ignore[arg-type]
    assert req_ws.due_at is None
    req_valid = IssueCreateRequest(title="测试合法日期", due_at="2026-12-30")  # type: ignore[arg-type]
    assert req_valid.due_at == date(2026, 12, 30)

    tr = TransitionRequest(to_status="in_progress", expected_lock_version=1, reason="推进", due_at="")  # type: ignore[arg-type]
    assert tr.due_at is None


def test_must_change_password_blocks_business_api_and_allows_self_service():
    init_pw = _make_password()
    new_pw = _make_password()
    with SessionLocal() as db:
        if not db.query(AssetRole).filter_by(role_code="platform_admin").first():
            db.add(AssetRole(role_code="platform_admin", role_name_cn="平台管理员", role_type="builtin"))
            db.flush()
        user = auth_service.create_local_user(
            db,
            username="r227_mustchg_u",
            password=init_pw,
            user_identifier="r227_mustchg_u",
            must_change_password=True,
            enabled=True,
        )
        db.add(AssetUserRole(user_identifier=user.user_identifier, role_code="platform_admin", status="active"))
        db.commit()

    client = TestClient(app)
    csrf = {"X-Requested-With": "XMLHttpRequest"}

    login = client.post("/api/v1/auth/login", json={"username": "r227_mustchg_u", "password": init_pw}, headers=csrf)
    assert login.status_code == 200
    token = login.json()["data"]["accessToken"]
    headers = {"Authorization": f"Bearer {token}", **csrf}

    # Self-service /me is allowed so the frontend can display the forced password-change modal.
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["must_change_password"] is True

    # Business APIs must be rejected with 403 while must_change_password is True.
    blocked = client.get("/api/v1/tables", headers=headers)
    assert blocked.status_code == 403
    body = blocked.json()
    assert body["code"] == 403
    assert body["data"] == {"must_change_password": True}

    # Changing password is allowed and clears must_change_password.
    chg = client.post(
        "/api/v1/auth/change-password",
        json={"old_password": init_pw, "new_password": new_pw},
        headers=headers,
    )
    assert chg.status_code == 200

    relogin = client.post("/api/v1/auth/login", json={"username": "r227_mustchg_u", "password": new_pw}, headers=csrf)
    assert relogin.status_code == 200
    new_token = relogin.json()["data"]["accessToken"]
    ok = client.get("/api/v1/tables", headers={"Authorization": f"Bearer {new_token}", **csrf})
    assert ok.status_code == 200


def test_quality_issue_create_accepts_empty_due_at_string():
    pw = _make_password()
    with SessionLocal() as db:
        if not db.query(AssetRole).filter_by(role_code="platform_admin").first():
            db.add(AssetRole(role_code="platform_admin", role_name_cn="平台管理员", role_type="builtin"))
            db.flush()
        user = auth_service.create_local_user(
            db,
            username="r227_qi_admin",
            password=pw,
            user_identifier="r227_qi_admin",
            must_change_password=False,
            enabled=True,
        )
        db.add(AssetUserRole(user_identifier=user.user_identifier, role_code="platform_admin", status="active"))
        db.commit()

    client = TestClient(app)
    csrf = {"X-Requested-With": "XMLHttpRequest"}
    login = client.post("/api/v1/auth/login", json={"username": "r227_qi_admin", "password": pw}, headers=csrf)
    assert login.status_code == 200
    token = login.json()["data"]["accessToken"]
    headers = {"Authorization": f"Bearer {token}", **csrf}

    resp = client.post(
        "/api/v1/quality-issues",
        json={
            "title": "R227 空计划完成日回归测试",
            "description": "不填计划完成日应成功登记",
            "severity": "medium",
            "priority": "P3",
            "due_at": "",
        },
        headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    data = resp.json().get("data") or resp.json()
    issue = data.get("issue") if isinstance(data, dict) and "issue" in data else data
    assert issue["due_at"] is None

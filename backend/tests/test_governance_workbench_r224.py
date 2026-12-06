# -*- coding: utf-8 -*-
"""224 B1：关系审批双权限码兼容与值域批量确认锁内防呆测试。

覆盖 224 计划 §2 S1.5 新增 3 组后端合同：
  1. 仅具备 ``asset.relation.review`` 权限（目录页码，非管理员角色）调用
     POST /api/v1/relation-reviews/{id}/approve、/reject 与 /batch 均成功
     ——修复历史单码 ``relation:review`` 错配导致按目录授权角色 403；
     permissions.py 的 133 条 RESOURCE_CATALOG 与默认授权零改动；
  2. ``batch_confirm_value_domains`` 含占位含义（"待人工核实"/空白）行 →
     409 且 detail 含 ``placeholder_ids``，库内状态不变、零版本新增
     （占位含义绝不放行为 confirmed）；
  3. ``batch_confirm_value_domains`` 对 ``deprecated`` 行 → 409 且无版本新增
     （deprecated 校验已移入 with_for_update 锁内，以锁定行状态为准）。
"""

from __future__ import annotations

import hashlib

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.db import engine
from app.models.asset import AssetRelationReview
from app.models.governance import ApiKey
from app.models.governance_base import AssetRole, AssetRolePermission, AssetUserRole
from app.models.value_domain import (
    AssetColumnValueDomain,
    AssetColumnValueDomainVersion,
)
from app.services import governance_workbench_service as gws

REVIEWER_TOKEN = "test-token-r224-reviewer-2026"
REVIEWER = "test-r224-reviewer"
REVIEWER_HEADERS = {"Authorization": f"Bearer {REVIEWER_TOKEN}"}


@pytest.fixture()
def db_session():
    Session = sessionmaker(bind=engine)
    s = Session()
    try:
        yield s
    finally:
        s.close()


def _grant_reviewer_role(db) -> None:
    """非管理员角色：仅含目录页码 asset.relation.review 一个权限码（裸资源行）。"""
    if not db.query(ApiKey).filter(ApiKey.key_name == "test-r224-reviewer").first():
        db.add(ApiKey(
            key_name="test-r224-reviewer",
            token_hash=hashlib.sha256(REVIEWER_TOKEN.encode()).hexdigest(),
            user_identifier=REVIEWER,
        ))
    if not db.query(AssetRole).filter(AssetRole.role_code == "r224_reviewer").first():
        db.add(AssetRole(
            role_code="r224_reviewer", role_name_cn="关系复核员", role_type="custom"))
    exists = db.query(AssetRolePermission).filter(
        AssetRolePermission.role_code == "r224_reviewer",
        AssetRolePermission.resource == "asset.relation.review",
    ).first()
    if not exists:
        # action="" 属裸资源 action（BARE_RESOURCE_ACTIONS），归一后即资源本身
        db.add(AssetRolePermission(
            role_code="r224_reviewer", resource="asset.relation.review", action=""))
    if not db.query(AssetUserRole).filter(
        AssetUserRole.user_identifier == REVIEWER,
        AssetUserRole.role_code == "r224_reviewer",
    ).first():
        db.add(AssetUserRole(
            user_identifier=REVIEWER, role_code="r224_reviewer", status="active"))
    db.commit()


def _safe_draft(db) -> AssetRelationReview:
    """safe 桶草稿（sample_pass 正样本、双端点齐全），审批门禁可放行。"""
    row = AssetRelationReview(
        from_table="HIS.PAT_VISIT", from_columns="PATIENT_ID",
        to_table="HIS.PAT_MASTER_INDEX", to_columns="PATIENT_ID",
        join_condition="HIS.PAT_VISIT.PATIENT_ID = HIS.PAT_MASTER_INDEX.PATIENT_ID",
        validation_status="sample_pass", source_evidence="r224-b1",
        confidence="B", review_status="draft")
    db.add(row)
    db.commit()
    return row


def _vd(db, **kw) -> AssetColumnValueDomain:
    defaults = dict(
        system_code="R224", source_code="SRC", schema_name="S",
        table_name="T", column_name="C", code="1", meaning="正常含义",
        domain_kind="enum", status="pending", conflict_status="none")
    defaults.update(kw)
    row = AssetColumnValueDomain(**defaults)
    db.add(row)
    db.flush()
    return row


def _version_count(db, domain_id: int) -> int:
    return len(db.scalars(
        select(AssetColumnValueDomainVersion)
        .where(AssetColumnValueDomainVersion.domain_id == domain_id)).all())


# =====================================================================
# 组 1：关系审批双权限码（224 B1 S1.1）
# =====================================================================


class TestRelationReviewDualPermissionCode:

    def test_approve_with_catalog_permission_code(self, client, db_session):
        """仅目录页码 asset.relation.review 的角色 approve 不再 403。"""
        _grant_reviewer_role(db_session)
        row = _safe_draft(db_session)
        r = client.post(f"/api/v1/relation-reviews/{row.id}/approve",
                        headers=REVIEWER_HEADERS, json={"note": "r224 双码兼容"})
        assert r.status_code == 200, r.text
        assert r.json()["data"]["ok"] is True

    def test_reject_with_catalog_permission_code(self, client, db_session):
        """仅目录页码的角色 reject 不再 403，理由照常落库。"""
        _grant_reviewer_role(db_session)
        row = _safe_draft(db_session)
        r = client.post(f"/api/v1/relation-reviews/{row.id}/reject",
                        headers=REVIEWER_HEADERS, json={"note": "键类型不符"})
        assert r.status_code == 200, r.text
        assert r.json()["data"]["review_status"] == "rejected"

    def test_batch_with_catalog_permission_code(self, client, db_session):
        """仅目录页码的角色 /batch 不再 403，逐项结果全部 ok。"""
        _grant_reviewer_role(db_session)
        r1 = _safe_draft(db_session)
        r2 = _safe_draft(db_session)
        r = client.post("/api/v1/relation-reviews/batch", headers=REVIEWER_HEADERS,
                        json={"review_ids": [r1.id, r2.id], "action": "approve",
                              "note": "r224 批量"})
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["count"] == 2
        assert all(item["ok"] for item in data["results"])


# =====================================================================
# 组 2：值域批量确认锁内防呆（224 B1 S1.3 / S1.4）
# =====================================================================


class TestBatchConfirmValueDomainsGuard:

    def test_placeholder_meaning_409_with_placeholder_ids(self, db_session):
        """占位含义（待人工核实/空白）行 → 409 + placeholder_ids；库内不变。"""
        ok_row = _vd(db_session, code="1", meaning="正常含义")
        ph_row = _vd(db_session, code="2", meaning="待人工核实")
        empty_row = _vd(db_session, code="3", meaning="   ")
        db_session.commit()
        with pytest.raises(HTTPException) as ei:
            gws.batch_confirm_value_domains(
                db_session, "r224-tester",
                [ok_row.id, ph_row.id, empty_row.id], "r224 防呆")
        assert ei.value.status_code == 409
        detail = ei.value.detail
        assert "含占位含义条目" in detail["message"]
        assert set(detail["placeholder_ids"]) == {ph_row.id, empty_row.id}
        db_session.rollback()
        assert db_session.get(AssetColumnValueDomain, ok_row.id).status == "pending"
        assert db_session.get(AssetColumnValueDomain, ph_row.id).status == "pending"
        assert _version_count(db_session, ok_row.id) == 0

    def test_deprecated_rows_409_no_version_added(self, db_session):
        """deprecated 行混入批次 → 409（deprecated_ids）且无版本新增。"""
        dep_row = _vd(db_session, code="4", meaning="旧含义", status="deprecated")
        ok_row = _vd(db_session, code="5", meaning="正常含义")
        db_session.commit()
        with pytest.raises(HTTPException) as ei:
            gws.batch_confirm_value_domains(
                db_session, "r224-tester", [ok_row.id, dep_row.id], "r224")
        assert ei.value.status_code == 409
        assert ei.value.detail["deprecated_ids"] == [dep_row.id]
        db_session.rollback()
        assert db_session.get(AssetColumnValueDomain, ok_row.id).status == "pending"
        assert _version_count(db_session, ok_row.id) == 0

    def test_clean_batch_confirms_without_placeholder(self, db_session):
        """回归：无占位/无废弃的正常批次照常确认成功（防呆不误伤）。"""
        ok_row = _vd(db_session, code="6", meaning="正常含义")
        db_session.commit()
        result = gws.batch_confirm_value_domains(
            db_session, "r224-tester", [ok_row.id], "r224 回归")
        assert result["confirmed"] == [ok_row.id]
        db_session.rollback()
        assert db_session.get(AssetColumnValueDomain, ok_row.id).status == "confirmed"


# =====================================================================
# 组 3：占位判定 B4a 扩词表正负例（224-B4a P1 漏网修复）
# =====================================================================


class TestPlaceholderMeaningB4aWordList:

    def test_real_business_meanings_not_blocked(self):
        """防误伤红线：真实业务含义（含"待"字开头非占位词）一律返回 False。"""
        for meaning in ("待激活", "待修改密码", "待病案室审核", "待科主任审核",
                        "正常入库"):
            assert gws.is_placeholder_meaning(meaning) is False, meaning

    def test_b4a_placeholder_samples_blocked(self):
        """8.83 实测漏网样本：前缀 `实测取值` 与 4 类占位子串必须返回 True。"""
        for meaning in ("实测取值（含义待人工/字典确认）",
                        "观测码 0（业务语义待确认）",
                        "费用类别 A（活库观察，语义待人工确认）",
                        "收费项目分类（Q15 观察，含义待字典核）"):
            assert gws.is_placeholder_meaning(meaning) is True, meaning

    def test_blank_and_case_insensitive_prefix_blocked(self):
        """空/纯空白 → True；PLACEHOLDER 前缀大小写不敏感。"""
        assert gws.is_placeholder_meaning(None) is True
        assert gws.is_placeholder_meaning("") is True
        assert gws.is_placeholder_meaning("   ") is True
        assert gws.is_placeholder_meaning("placeholder 占位行") is True
        assert gws.is_placeholder_meaning("Placeholder-待补") is True

    def test_leading_whitespace_placeholder_blocked(self):
        """前导空白后命中前缀/子串同样拦截（strip 后判定）。"""
        assert gws.is_placeholder_meaning("  实测取值（含义待人工）") is True
        assert gws.is_placeholder_meaning("正常入库") is False

    def test_b4a_placeholder_row_batch_confirm_409(self, db_session):
        """集成：含 `实测取值（含义待人工/字典确认）` 行的批次 → 409 placeholder_ids。"""
        ok_row = _vd(db_session, code="7", meaning="正常入库")
        ph_row = _vd(db_session, code="8",
                     meaning="实测取值（含义待人工/字典确认）")
        db_session.commit()
        with pytest.raises(HTTPException) as ei:
            gws.batch_confirm_value_domains(
                db_session, "r224-b4a-tester",
                [ok_row.id, ph_row.id], "r224-b4a 漏网回归")
        assert ei.value.status_code == 409
        assert ei.value.detail["placeholder_ids"] == [ph_row.id]
        db_session.rollback()
        assert db_session.get(AssetColumnValueDomain, ok_row.id).status == "pending"
        assert _version_count(db_session, ok_row.id) == 0

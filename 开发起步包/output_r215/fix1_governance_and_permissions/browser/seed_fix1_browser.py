# -*- coding: utf-8 -*-
"""PKG-FIX-1 浏览器复拍 seed（本包专属，幂等，仅隔离库）。

硬断言 data_asset_test。在 Day4 d4wb 种子之上补齐：
1. 待审分类提案 3 条（pending_approval + proposal_hash，提案人≠gov-approver-b，
   满足职责分离可批）；
2. asset-editor 本地账号（asset_editor 画像：无 ds.read，有值域 read/confirm +
   asset.relation.review）——验证工作台自动落值域 Tab 且零分类请求。

用法（Git Bash dev_env 同进程）：
  backend/.venv/Scripts/python.exe 开发起步包/output_r215/fix1_governance_and_permissions/browser/seed_fix1_browser.py
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402
from app.models.auth import AuthUser  # noqa: E402
from app.models.dataset import AssetDsClassification  # noqa: E402
from app.models.governance_base import AssetRolePermission, AssetUserRole  # noqa: E402
from app.services import auth_service  # noqa: E402

db_name = engine.url.database
assert db_name == "data_asset_test", f"非隔离测试库，拒绝执行：{db_name}"

PREFIX = "fix1wb"
E_USER = "asset-editor"
E_PASSWORD = "Fix1@2026e"

P3 = {"protection_level": "P3", "personal_info": "personal",
      "usage_constraints": {"purposes": ["research"], "export_allowed": True,
                            "training_allowed": True}}


def seed_pending_proposals(db) -> int:
    """3 条待审批提案（含 proposal_hash；提案人 seed 机器账号，B 可审）。"""
    n = 0
    for i in range(3):
        ref = f"table:{PREFIX}:prop:{i:02d}"
        if db.scalar(select(AssetDsClassification.id).where(
                AssetDsClassification.object_ref == ref,
                AssetDsClassification.status == "pending_approval")):
            continue
        db.add(AssetDsClassification(
            object_type="table", object_ref=ref, labels=P3,
            protection_level="P3", status="pending_approval",
            version=1, classified_by=f"{PREFIX}-proposer", label_source="manual",
            classification_schema_version="b02_v1",
            object_physical_key={"source_code": "ods_8_216", "schema_name": "HIS",
                                 "table_name": ref.split(":")[-1]},
            evidence={"name_signal": True, "domain": "检验", "comment": "提案样本"},
            proposal_hash=hashlib.sha256(ref.encode()).hexdigest()))
        n += 1
    return n


def seed_asset_editor(db) -> str:
    user = db.query(AuthUser).filter(AuthUser.username == E_USER).first()
    if not user:
        user = auth_service.create_local_user(
            db, username=E_USER, password=E_PASSWORD,
            user_identifier=E_USER, must_change_password=False, enabled=True)
    else:
        auth_service.change_password(db, user, old_password=None,
                                     new_password=E_PASSWORD, force=True)
        user.enabled = True
        user.must_change_password = False
        user.locked_until = None
        user.failed_login_count = 0
    # asset_editor 画像（无 ds.read / ds.classification.*；值域+关系可审）
    perms = ["asset", "asset.graph.view", "asset.relation.review",
             "value_domain", "value_domain.read", "value_domain.submit",
             "value_domain.confirm"]
    db.query(AssetRolePermission).filter(AssetRolePermission.role_code == E_USER).delete()
    for code in perms:
        db.add(AssetRolePermission(role_code=E_USER, resource=code, action="access"))
    if not db.query(AssetUserRole).filter(
            AssetUserRole.user_identifier == E_USER,
            AssetUserRole.role_code == E_USER).first():
        db.add(AssetUserRole(user_identifier=E_USER, role_code=E_USER,
                             granted_by=f"{PREFIX}-seed"))
    return E_USER


def main() -> None:
    db = SessionLocal()
    try:
        n1 = seed_pending_proposals(db)
        u = seed_asset_editor(db)
        db.commit()
        print(f"seed_fix1_ok pending_proposals={n1} asset_editor={u}")
    finally:
        db.close()


if __name__ == "__main__":
    main()

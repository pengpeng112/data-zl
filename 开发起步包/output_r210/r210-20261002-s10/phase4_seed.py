# -*- coding: utf-8 -*-
"""阶段4：权限 seed（生产）。预览 diff → 一次性 admin ApiKey → POST /permissions/seed
→ 回读 → 删 key。凭据/token 只存进程内存，不落输出。"""
import hashlib
import json
import secrets
import urllib.request
from datetime import datetime, timedelta, timezone

from app.core.db import SessionLocal
from app.models.governance import ApiKey
from app.models.governance_base import AssetUserRole, AssetPermissionResource, AssetRolePermission, GovernAuditLog

BASE = "http://127.0.0.1:8000"
UID = "ai_r210_s10_seed"

DS_CODES = ["dataset_security", "ds.read", "ds.manage", "ds.classification.manage",
            "ds.classification.review", "ds.grant.request", "ds.grant.approve",
            "ds.grant.manage", "ds.version.publish", "ds.export.request",
            "ds.export.approve", "ds.export.execute", "ds.p4.access"]
ROLES_EXPECT = {
    "platform_admin": DS_CODES,
    "approver": ["dataset_security", "ds.read", "ds.classification.review",
                 "ds.grant.approve", "ds.version.publish", "ds.export.approve"],
    "asset_viewer": ["dataset_security", "ds.read"],
    "quality_admin": ["dataset_security", "ds.read"],
}

out = {"phase": "4_permission_seed", "steps": {}}
db = SessionLocal()
token = secrets.token_urlsafe(24)
thash = hashlib.sha256(token.encode()).hexdigest()
try:
    # ── 1) 预览（只读）：catalog 中尚不存在于库的资源 + 各角色将新增的 access 行
    existing = {r[0] for r in db.query(AssetPermissionResource.resource_code).all()}
    out["steps"]["preview_new_resources"] = [c for c in DS_CODES if c not in existing]
    pre_counts = {}
    for role, codes in ROLES_EXPECT.items():
        have = {r[0] for r in db.query(AssetRolePermission.resource).filter(
            AssetRolePermission.role_code == role,
            AssetRolePermission.resource.in_(codes),
            AssetRolePermission.action == "access").all()}
        pre_counts[role] = sorted(set(codes) - have)
    out["steps"]["preview_new_role_grants"] = pre_counts
    out["steps"]["preview_total_resources_before"] = len(existing)

    # ── 2) 铸一次性 admin key（audited）
    key = ApiKey(key_name="s10-seed-admin", token_hash=thash, user_identifier=UID,
                 enabled=True, expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
    db.add(key)
    db.flush()
    db.add(AssetUserRole(user_identifier=UID, role_code="platform_admin", status="active",
                         valid_from=datetime.now(timezone.utc)))
    db.add(GovernAuditLog(module="admin", entity_type="api_key", entity_ref=str(key.id),
                          action="create_one_time_seed",
                          after_data={"key_name": "s10-seed-admin", "user_identifier": UID,
                                      "purpose": "210 S10 权限 seed：ds.* 目录入生产（用后即删）"},
                          operator="ai:r210-s10"))
    db.commit()
    out["steps"]["minted_key_id"] = key.id

    # ── 3) POST seed
    req = urllib.request.Request(BASE + "/api/v1/permissions/seed", method="POST",
                                 headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=60) as r:
        out["steps"]["seed_response"] = {"status": r.status, "body": json.loads(r.read().decode())}

    # ── 4) 回读
    after = {r[0] for r in db.query(AssetPermissionResource.resource_code).all()}
    out["steps"]["readback_total_resources_after"] = len(after)
    out["steps"]["readback_ds_resources"] = sorted(c for c in after if c.startswith("ds.") or c == "dataset_security")
    rb = {}
    for role, codes in ROLES_EXPECT.items():
        have = {r[0] for r in db.query(AssetRolePermission.resource).filter(
            AssetRolePermission.role_code == role,
            AssetRolePermission.resource.in_(DS_CODES),
            AssetRolePermission.action == "access").all()}
        rb[role] = {"expected": codes, "missing": sorted(set(codes) - have),
                    "unexpected_ds": sorted(have - set(codes))}
    out["steps"]["readback_role_grants"] = rb
    out["steps"]["ok"] = all(not v["missing"] and not v["unexpected_ds"] for v in rb.values()) \
        and len(out["steps"]["readback_ds_resources"]) == 13
finally:
    # ── 5) 删 key（无论成败）
    db.query(ApiKey).filter(ApiKey.token_hash == thash).delete()
    db.query(AssetUserRole).filter(AssetUserRole.user_identifier == UID).delete()
    db.add(GovernAuditLog(module="admin", entity_type="api_key", entity_ref="s10-seed-admin",
                          action="delete_one_time_seed",
                          after_data={"user_identifier": UID, "note": "210 S10 权限 seed 完成即删"},
                          operator="ai:r210-s10"))
    db.commit()
    db.close()
    db2 = SessionLocal()
    out["steps"]["residual_keys"] = db2.query(ApiKey).filter(ApiKey.token_hash == thash).count()
    out["steps"]["residual_roles"] = db2.query(AssetUserRole).filter(
        AssetUserRole.user_identifier == UID).count()
    db2.close()

print(json.dumps(out, ensure_ascii=False, indent=1))

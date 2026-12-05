# -*- coding: utf-8 -*-
"""阶段7-3：清理一次性验证身份（账户/key/角色），审计并复核残留。"""
import json
from datetime import datetime, timezone

from app.core.db import SessionLocal
from app.models.auth import AuthUser
from app.models.governance import ApiKey
from app.models.governance_base import AssetUserRole, GovernAuditLog

UIDS = ["ai_r210_s10_admin1", "ai_r210_s10_admin2", "r210s10_viewer", "r210s10_plain",
        "ai_r210_s10_seed", "ai_r210_s10_import", "ai_r210_s10_rp"]
UNAMES = ["r210s10_viewer", "r210s10_plain"]

out = {"phase": "7_cleanup", "deleted": {}, "residual": {}}
db = SessionLocal()
try:
    db.add(GovernAuditLog(module="admin", entity_type="accounts", entity_ref="r210s10_*",
                          action="delete_one_time_verify",
                          after_data={"note": "210 S10 生产验证完成，一次性身份删除",
                                      "uids": UIDS}, operator="ai:r210-s10"))
    out["deleted"]["auth_users"] = db.query(AuthUser).filter(
        AuthUser.username.in_(UNAMES)).delete(synchronize_session=False)
    out["deleted"]["api_keys"] = db.query(ApiKey).filter(
        ApiKey.user_identifier.in_(UIDS)).delete(synchronize_session=False)
    out["deleted"]["asset_user_roles"] = db.query(AssetUserRole).filter(
        AssetUserRole.user_identifier.in_(UIDS)).delete(synchronize_session=False)
    db.commit()
finally:
    db.close()

db2 = SessionLocal()
try:
    out["residual"]["auth_users"] = db2.query(AuthUser).filter(
        AuthUser.username.in_(UNAMES)).count()
    out["residual"]["api_keys"] = db2.query(ApiKey).filter(
        ApiKey.user_identifier.in_(UIDS)).count()
    out["residual"]["asset_user_roles"] = db2.query(AssetUserRole).filter(
        AssetUserRole.user_identifier.in_(UIDS)).count()
    out["residual"]["active_confirmed_labels"] = db2.execute(
        __import__("sqlalchemy").text(
            "select count(*) from asset.asset_ds_classifications "
            "where status='active' and label_source='confirmed'")).scalar_one()
    out["residual"]["active_candidate_labels"] = db2.execute(
        __import__("sqlalchemy").text(
            "select count(*) from asset.asset_ds_classifications "
            "where status='active' and label_source='candidate'")).scalar_one()
finally:
    db2.close()
out["finished_at"] = datetime.now(timezone.utc).isoformat()
print(json.dumps(out, ensure_ascii=False, indent=1))

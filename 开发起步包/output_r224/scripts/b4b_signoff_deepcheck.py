"""224-B4b S3.2 深度复查（只读）：分类 label_source 口径 + 今日全量审计 + 用户操作痕迹。"""
import json

from sqlalchemy import text

from app.core.db import SessionLocal

db = SessionLocal()
out = {}

# 1) 分类表字段全景与 label_source 口径
out["cls_label_source_dist"] = {str(r["label_source"]): int(r["n"]) for r in db.execute(text(
    "SELECT label_source, COUNT(*) AS n FROM asset.asset_ds_classifications "
    "GROUP BY label_source")).mappings().all()}
# 找分类表全部状态类字段
out["cls_cols"] = [r["column_name"] for r in db.execute(text(
    "SELECT column_name FROM information_schema.columns "
    "WHERE table_schema='asset' AND table_name='asset_ds_classifications' "
    "ORDER BY ordinal_position")).mappings().all()]

# 2) 今日（12-06）全部审计逐条
out["audit_today"] = [dict(r) for r in db.execute(text(
    "SELECT id, module, action, operator, entity_ref, created_at::text AS at "
    "FROM asset.asset_govern_audit_logs "
    "WHERE created_at >= '2026-12-06 00:00:00+08' ORDER BY id")).mappings().all()]

# 3) 12-06 当天用户可能的签批动作痕迹（任何表 updated 痕迹）
out["vd_status_dist_today"] = {str(r["status"]): int(r["n"]) for r in db.execute(text(
    "SELECT status, COUNT(*) AS n FROM asset.asset_column_value_domains GROUP BY status"
)).mappings().all()}
out["vd_updated_today"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_column_value_domains WHERE updated_at >= '2026-12-06 00:00:00+08'"
)).scalar())
out["reviews_updated_today"] = int(db.execute(text(
    "SELECT COUNT(*) FROM asset.asset_relation_reviews WHERE updated_at >= '2026-12-06 00:00:00+08'"
)).scalar())

# 4) identity 相关审计（用户裁决应留痕）
out["identity_audit_recent"] = [dict(r) for r in db.execute(text(
    "SELECT id, module, action, operator, entity_ref, created_at::text AS at "
    "FROM asset.asset_govern_audit_logs "
    "WHERE module LIKE '%identity%' OR action LIKE '%account%' OR action LIKE '%deactivate%' "
    "ORDER BY id DESC LIMIT 10")).mappings().all()]

db.close()
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

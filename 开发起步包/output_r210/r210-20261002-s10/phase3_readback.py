# -*- coding: utf-8 -*-
"""阶段3 回读：生产库迁移后对象验证（只读）。"""
import json
from sqlalchemy import create_engine, text
from app.core.config import settings

out = {}
eng = create_engine(str(settings.db_url), connect_args={"connect_timeout": 8})
with eng.connect() as c:
    out["alembic_version"] = c.execute(text("select version_num from public.alembic_version")).scalar_one()
    tabs = {r[0] for r in c.execute(text(
        "select table_name from information_schema.tables where table_schema='asset'"))}
    out["ds_tables_present"] = {t: t in tabs for t in [
        "asset_ds_classifications", "asset_ds_grants", "asset_ds_datasets",
        "asset_ds_dataset_versions", "asset_ds_facts", "asset_ds_exports",
        "asset_ds_version_members", "asset_ds_revocation_ledger"]}
    out["quality_tables_present"] = {t: t in tabs for t in [
        "asset_quality_runs", "asset_quality_vendors", "asset_quality_notifications",
        "asset_quality_control_revisions"]}
    idx = {r[0] for r in c.execute(text(
        "select indexname from pg_indexes where schemaname='asset'"))}
    out["uq_ds_cls_single_active"] = "uq_ds_cls_single_active" in idx
    out["ds_indexes"] = {i: (i in idx) for i in [
        "ix_ds_vm_version", "ix_ds_revocation_target", "ix_ds_revocation_pending"]}
    cols = {(r[0], r[1]) for r in c.execute(text(
        "select table_name, column_name from information_schema.columns where table_schema='asset'"))}
    out["cols_210"] = {f"{t}.{cn}": ((t, cn) in cols) for t, cn in [
        ("asset_ds_classifications", "schema_version"),
        ("asset_ds_classifications", "label_source"),
        ("asset_ds_classifications", "proposal_hash"),
        ("asset_ds_classifications", "effective_at"),
        ("asset_ds_classifications", "retention_until"),
        ("asset_ds_grants", "requested_by"),
        ("asset_ds_grants", "approved_at"),
        ("asset_ds_grants", "project_code"),
        ("asset_ds_dataset_versions", "frozen_by"),
        ("asset_ds_exports", "requested_by"),
        ("asset_ds_exports", "approved_by"),
        ("asset_ds_exports", "approval_hash"),
        ("asset_ds_exports", "artifact_uri"),
        ("asset_ds_exports", "file_sha256"),
        ("asset_ds_exports", "row_count"),
    ]}
    out["grants_approved_by_nullable"] = c.execute(text(
        "select is_nullable from information_schema.columns "
        "where table_schema='asset' and table_name='asset_ds_grants' and column_name='approved_by'"
    )).scalar_one()
    # 行数守恒：迁移只加对象不动数据
    out["ds_counts"] = {t: c.execute(text(f"select count(*) from asset.{t}")).scalar_one()
                        for t in ["asset_ds_classifications", "asset_ds_grants", "asset_ds_datasets"]}
    out["permission_ds_after_207seed"] = c.execute(text(
        "select count(*) from asset.asset_permission_resources where resource_code like 'ds.%'")).scalar_one()
    out["asset_tables_count"] = len(tabs)
print(json.dumps(out, ensure_ascii=False, indent=1))

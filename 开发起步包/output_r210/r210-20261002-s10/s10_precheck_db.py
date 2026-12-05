# -*- coding: utf-8 -*-
"""210 S10 阶段0：生产库 data_asset 只读预检（零写入）。
会话级 REPEATABLE READ + READ ONLY；单条超时10s；不提交。输出 JSON。"""
import json
from sqlalchemy import create_engine, text
from app.core.config import settings

out = {"target": None, "ok": False, "checks": {}}

url = str(settings.db_url)
eng = create_engine(url, connect_args={"connect_timeout": 8})

DS_TABLES = ["asset_ds_classifications", "asset_ds_grants", "asset_ds_datasets",
             "asset_ds_dataset_versions", "asset_ds_facts", "asset_ds_exports",
             "asset_ds_batches", "asset_ds_identity_maps", "asset_ds_quality_assertions",
             "asset_ds_version_members", "asset_ds_revocation_ledger"]

try:
    with eng.connect() as c:
        c.execute(text("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        c.execute(text("SET SESSION default_transaction_read_only = on"))
        c.execute(text("SET statement_timeout = 10000"))
        c.execute(text("COMMIT"))  # 结束设置所在事务，后续查询走统一快照

        out["target"] = tuple(c.execute(text("select current_database(), current_user")).one())

        tabs = {r[0] for r in c.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='asset'"))}
        out["checks"]["asset_tables_count"] = len(tabs)
        out["checks"]["ds_table_presence"] = {t: (t in tabs) for t in DS_TABLES}

        ds_counts = {}
        for t in DS_TABLES:
            if t in tabs:
                ds_counts[t] = c.execute(text(f"SELECT count(*) FROM asset.{t}")).scalar_one()
        out["checks"]["ds_table_counts"] = ds_counts

        pr = {}
        for pat in ["ds.%", "quality.%", "dataset%"]:
            pr[pat] = c.execute(text(
                "SELECT count(*) FROM asset.asset_permission_resources WHERE resource_code LIKE :p"),
                {"p": pat}).scalar_one()
        out["checks"]["permission_resource_counts"] = pr

        obj = {}
        idx = {r[0] for r in c.execute(text(
            "SELECT indexname FROM pg_indexes WHERE schemaname='asset'"))}
        for i in ["uq_ds_cls_single_active", "ix_ds_vm_version", "ix_ds_revocation_target",
                  "ix_ds_revocation_pending"]:
            obj[f"index:{i}"] = i in idx
        cols = {(r[0], r[1]) for r in c.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='asset'"))}
        for t, cn in [
            ("asset_ds_classifications", "schema_version"),
            ("asset_ds_classifications", "label_source"),
            ("asset_ds_classifications", "proposal_hash"),
            ("asset_ds_grants", "requested_by"),
            ("asset_ds_grants", "project_code"),
            ("asset_ds_dataset_versions", "frozen_by"),
            ("asset_ds_exports", "approved_by"),
            ("asset_ds_exports", "approval_hash"),
            ("asset_ds_exports", "artifact_uri"),
            ("asset_quality_issues", "merged_into"),
            ("asset_quality_controls", "last_run_at"),
        ]:
            obj[f"col:{t}.{cn}"] = (t, cn) in cols
        for t in ["asset_quality_control_revisions", "asset_quality_runs",
                  "asset_quality_vendors", "asset_quality_notifications"]:
            obj[f"table:{t}"] = t in tabs
        out["checks"]["pending_migration_objects"] = obj

        out["checks"]["ds_grants_approved_by_nullable"] = c.execute(text(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_schema='asset' AND table_name='asset_ds_grants' AND column_name='approved_by'"
        )).scalar_one_or_none()

        out["checks"]["platform_metadata"] = {
            "asset_tables": c.execute(text("SELECT count(*) FROM asset.asset_tables")).scalar_one(),
            "asset_columns": c.execute(text("SELECT count(*) FROM asset.asset_columns")).scalar_one(),
        }
        c.execute(text("ROLLBACK"))
    out["ok"] = True
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"[:500]

print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

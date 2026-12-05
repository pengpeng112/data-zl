"""Read-only platform classification audit; aggregate metadata only, no source data.

Run from repository root. Uses the global sjzc SSH channel; never reads credentials.
Statement budget: 10 seconds; transaction and SSH budget: 60 seconds.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SJZC = Path.home() / ".zcode/skills/sjzc/scripts/sjzc_query.py"

QUERIES = {
    "identity": "SELECT json_build_object('database',current_database(),'transaction_read_only',current_setting('transaction_read_only'),'observed_at',current_timestamp,'migration', (SELECT version_num FROM public.alembic_version LIMIT 1))",
    "metadata_totals": "SELECT json_build_object('systems',(SELECT count(*) FROM asset.asset_systems),'sources',(SELECT count(*) FROM asset.asset_data_sources),'enabled_sources',(SELECT count(*) FROM asset.asset_data_sources WHERE enabled),'tables',(SELECT count(*) FROM asset.asset_tables),'columns',(SELECT count(*) FROM asset.asset_columns))",
    "table_coverage": "SELECT json_build_object('total',count(*),'domain_missing',count(*) FILTER (WHERE nullif(btrim(domain),'') IS NULL),'source_missing',count(*) FILTER (WHERE nullif(btrim(source_code),'') IS NULL),'namespace_missing',count(*) FILTER (WHERE nullif(btrim(namespace_name),'') IS NULL),'role_missing',count(*) FILTER (WHERE nullif(btrim(table_role),'') IS NULL)) FROM asset.asset_tables",
    "table_domains": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT coalesce(nullif(btrim(domain),''),'UNCLASSIFIED') AS domain,count(*) AS objects FROM asset.asset_tables GROUP BY 1 ORDER BY 2 DESC LIMIT 20) r",
    "table_review_states": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT include_status,review_status,count(*) AS objects FROM asset.asset_tables GROUP BY 1,2 ORDER BY 3 DESC LIMIT 30) r",
    "column_sensitivity": "SELECT json_build_object('total',count(*),'sensitive_true',count(*) FILTER (WHERE is_sensitive IS TRUE),'sensitive_false',count(*) FILTER (WHERE is_sensitive IS FALSE),'sensitive_null',count(*) FILTER (WHERE is_sensitive IS NULL),'semantic_missing',count(*) FILTER (WHERE nullif(btrim(semantic_type),'') IS NULL),'source_missing',count(*) FILTER (WHERE nullif(btrim(source_code),'') IS NULL),'name_signal_columns',count(*) FILTER (WHERE upper(column_name) ~ '(PATIENT_NAME|ID_NO|ID_CARD|IDENTITY_NO|PHONE|MOBILE|ADDRESS|TEL_NO)'),'name_signal_marked_sensitive',count(*) FILTER (WHERE upper(column_name) ~ '(PATIENT_NAME|ID_NO|ID_CARD|IDENTITY_NO|PHONE|MOBILE|ADDRESS|TEL_NO)' AND is_sensitive IS TRUE)) FROM asset.asset_columns",
    "per_system": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT system_code,count(*) AS tables,count(*) FILTER (WHERE nullif(btrim(domain),'') IS NULL) AS domain_missing,count(*) FILTER (WHERE nullif(btrim(source_code),'') IS NULL) AS source_missing FROM asset.asset_tables GROUP BY 1 ORDER BY 2 DESC LIMIT 100) r",
    "ds_tables": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT c.relname AS name,c.reltuples::bigint AS estimated_rows,pg_total_relation_size(c.oid) AS total_bytes FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='asset' AND c.relname LIKE 'asset_ds_%' AND c.relkind='r' ORDER BY 1) r",
    "ds_policy_states": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT object_type,status,protection_level,count(*) AS objects FROM asset.asset_ds_classifications GROUP BY 1,2,3 ORDER BY 1,2,3 LIMIT 100) r",
    "ds_exact_counts": "SELECT json_build_object('classifications',(SELECT count(*) FROM asset.asset_ds_classifications),'grants',(SELECT count(*) FROM asset.asset_ds_grants),'datasets',(SELECT count(*) FROM asset.asset_ds_datasets),'versions',(SELECT count(*) FROM asset.asset_ds_dataset_versions),'exports',(SELECT count(*) FROM asset.asset_ds_exports))",
    "ds_grant_states": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT resource_type,status,count(*) AS grants FROM asset.asset_ds_grants GROUP BY 1,2 ORDER BY 1,2 LIMIT 50) r",
    "ds_version_states": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT status,count(*) AS versions FROM asset.asset_ds_dataset_versions GROUP BY 1 ORDER BY 1 LIMIT 30) r",
    "ds_permissions": "SELECT coalesce(json_agg(r),'[]'::json) FROM (SELECT role_code,resource,action FROM asset.asset_role_permissions WHERE resource LIKE 'ds.%' OR resource LIKE 'dataset%' ORDER BY 1,2,3 LIMIT 200) r",
    "physical_key_duplicates": "SELECT json_build_object('table_duplicate_groups',(SELECT count(*) FROM (SELECT source_code,namespace_name,schema_name,table_name FROM asset.asset_tables WHERE nullif(source_code,'') IS NOT NULL GROUP BY 1,2,3,4 HAVING count(*)>1) x),'column_duplicate_groups',(SELECT count(*) FROM (SELECT source_code,namespace_name,schema_name,table_name,column_name FROM asset.asset_columns WHERE nullif(source_code,'') IS NOT NULL GROUP BY 1,2,3,4,5 HAVING count(*)>1) y))",
}


def main() -> None:
    spec = importlib.util.spec_from_file_location("sjzc_audit", SJZC)
    if spec is None or spec.loader is None:
        raise RuntimeError("sjzc channel unavailable")
    channel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(channel)
    pieces = ["BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY", "SET LOCAL statement_timeout = '10000ms'", "SET LOCAL lock_timeout = '1000ms'", "SET LOCAL idle_in_transaction_session_timeout = '20000ms'"]
    for name, sql in QUERIES.items():
        pieces.append("SELECT jsonb_build_object('section','" + name + "','data',q.v) FROM (" + sql + ") AS q(v)")
    pieces.append("ROLLBACK")
    output = channel._ssh_psql(";\n".join(pieces) + ";", timeout=60)
    sections = {}
    for line in output.splitlines():
        if line.startswith("{"):
            row = json.loads(line)
            sections[row["section"]] = row["data"]
    if len(sections) != len(QUERIES) or sections["identity"]["transaction_read_only"] != "on":
        raise RuntimeError("Incomplete read-only audit")
    result = {
        "task": "210", "status": "READ_ONLY_PLATFORM_VERIFIED",
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "channel": "global sjzc -> SSH 10.10.8.83 -> platform PostgreSQL data_asset",
        "scope": "asset metadata and dataset policy aggregates; no business source connections or patient rows",
        "statement_timeout_ms": 10000, "ssh_timeout_seconds": 60,
        "data_writes": 0, "business_source_queries": 0,
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "sections": sections,
    }
    local_paths = ["app/api/v1/datasets.py", "app/services/dataset_security.py", "app/services/dataset_products.py", "app/services/dataset_pipeline.py", "app/models/dataset.py"]
    import hashlib
    remote_code = "import hashlib,json,pathlib\npaths=" + repr(local_paths) + "\nout={}\nfor p in paths:\n f=pathlib.Path('/app')/p\n out[p]=hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None\nprint(json.dumps(out))\n"
    proc = subprocess.run(["ssh", "-i", channel.SSH_KEY, *channel.SSH_OPTS, channel.SSH_TARGET, "docker exec -i data-asset-api python -"], input=remote_code.encode("ascii"), capture_output=True, timeout=30)
    if proc.returncode == 0:
        remote_hashes = json.loads(proc.stdout.decode("utf-8"))
        result["deployed_file_hashes"] = {p: {"local_sha256": hashlib.sha256((ROOT / 'backend' / p).read_bytes()).hexdigest(), "deployed_sha256": remote_hashes.get(p), "same": hashlib.sha256((ROOT / 'backend' / p).read_bytes()).hexdigest() == remote_hashes.get(p)} for p in local_paths}
    else:
        result["deployed_file_hashes"] = {"status": "BLOCKED_READONLY_FINGERPRINT"}
    target = ROOT / "开发起步包/210_数据资产安全分类分级功能核查与完善改进执行计划_结果.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

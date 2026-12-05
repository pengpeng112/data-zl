# -*- coding: utf-8 -*-
"""209 S0: 隔离测试库身份/占用者/数据归属只读核验（全部 SELECT，无写入）。
凭据来自环境变量 APP_TEST_DB_URL（dev_env.sh 推导），输出不回显口令。
"""
import json
import os
import sys

from sqlalchemy import create_engine, text

url = os.environ["APP_TEST_DB_URL"]
engine = create_engine(url)
out = {}

with engine.connect() as conn:
    ident = conn.execute(
        text("select current_database() db, current_user usr, "
             "inet_server_addr()::text saddr, inet_server_port() sport, version() ver")
    ).mappings().first()
    out["identity"] = dict(ident)

    dbs = [r[0] for r in conn.execute(
        text("select datname from pg_database where datname like 'data_asset%' order by 1"))]
    out["data_asset_databases"] = dbs

    acts = [dict(r) for r in conn.execute(text(
        "select pid, usename, application_name, client_addr::text caddr, state, "
        "backend_start::text bs, xact_start::text xs, left(query, 90) q "
        "from pg_stat_activity where datname = current_database() order by pid")).mappings().all()]
    out["pg_stat_activity_self_db"] = acts
    out["occupant_count_excluding_self"] = max(0, len(acts) - 1)

    # alembic 版本位置与值
    av = None
    loc = conn.execute(text(
        "select table_schema, table_name from information_schema.tables "
        "where table_name = 'alembic_version'")).mappings().all()
    out["alembic_version_tables"] = [dict(r) for r in loc]
    for r in loc:
        rows = conn.execute(text(
            f'select version_num from "{r["table_schema"]}".alembic_version')).fetchall()
        out.setdefault("alembic_version_rows", []).append(
            {"schema": r["table_schema"], "versions": [x[0] for x in rows]})

    # asset schema 表清单与估算行数（reltuples 只读估行，不做全表扫描）
    tbls = [dict(r) for r in conn.execute(text(
        "select c.relname, c.reltuples::bigint est_rows, pg_size_pretty(pg_total_relation_size"
        "(c.oid)) size from pg_class c join pg_namespace n on n.oid = c.relnamespace "
        "where n.nspname = 'asset' and c.relkind = 'r' order by c.relname")).mappings().all()]
    out["asset_tables"] = tbls
    out["asset_table_count"] = len(tbls)

    # 数据归属抽样：用户/角色/质量域行数（count 小表可接受；大表用 reltuples）
    for t in ("users", "roles", "quality_issues", "quality_controls", "quality_observations",
              "metadata_objects", "metadata_columns", "relations"):
        try:
            n = conn.execute(text(f"select count(*) from asset.{t}")).scalar()
            out.setdefault("sample_counts", {})[t] = n
        except Exception as exc:
            out.setdefault("sample_counts", {})[t] = f"ERR:{type(exc).__name__}"

engine.dispose()
print(json.dumps(out, ensure_ascii=False, indent=2, default=str))

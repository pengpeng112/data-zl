#!/bin/bash
# 阶段1 演练B：隔离库 data_asset_test downgrade -1 → upgrade 往返（含非空降级保护路径）
set -uo pipefail
LOG=/opt/data-asset/hotpatch/r210-20261002-s10/drill_b.log
ENVF=/etc/data-asset/backend.env
IMG=data-asset:r210-20261002-s10
DB=data_asset_test
exec > >(tee -a "$LOG") 2>&1
echo "=== drill B start $(date -Is) ==="

U=$(grep '^APP_DB_URL=' "$ENVF" | head -1 | cut -d= -f2-)
UM=$(printf '%s' "$U" | sed -E "s#(.*[/])[^/]*\$#\1$DB#")

echo "[1] pre-state"
docker run --rm -i --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" - <<'PYEOF'
from sqlalchemy import create_engine, text
import os
e = create_engine(os.environ["APP_DB_URL"])
with e.connect() as c:
    v = c.execute(text("select version_num from public.alembic_version")).scalar_one()
    ds = c.execute(text("select count(*) from asset.asset_ds_classifications")).scalar_one()
    ex = c.execute(text("select count(*) from asset.asset_ds_exports")).scalar_one()
    print(f"PRE version={v} ds_cls={ds} ds_exports={ex}")
PYEOF

echo "[2] downgrade -1 (c0d1e2f3a4b5 -> a9b8c7d6e5f4)"
docker run --rm --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" -m alembic -c /app/alembic.ini downgrade -1 2>&1 | tail -2
RC_D=$?

echo "[3] mid-state verify"
docker run --rm -i --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" - <<'PYEOF'
from sqlalchemy import create_engine, text
import os
e = create_engine(os.environ["APP_DB_URL"])
with e.connect() as c:
    v = c.execute(text("select version_num from public.alembic_version")).scalar_one()
    vm = c.execute(text("select count(*) from information_schema.tables where table_schema='asset' and table_name='asset_ds_version_members'")).scalar_one()
    nu = c.execute(text("select is_nullable from information_schema.columns where table_schema='asset' and table_name='asset_ds_grants' and column_name='approved_by'")).scalar_one()
    print(f"MID version={v} vm_table={vm} grants_approved_by_nullable={nu}")
PYEOF

echo "[4] upgrade back to head"
docker run --rm --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" -m alembic -c /app/alembic.ini upgrade head 2>&1 | tail -2
RC_U=$?

echo "[5] post-state verify"
docker run --rm -i --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" - <<'PYEOF'
from sqlalchemy import create_engine, text
import os
e = create_engine(os.environ["APP_DB_URL"])
with e.connect() as c:
    v = c.execute(text("select version_num from public.alembic_version")).scalar_one()
    vm = c.execute(text("select count(*) from information_schema.tables where table_schema='asset' and table_name='asset_ds_version_members'")).scalar_one()
    rev = c.execute(text("select count(*) from information_schema.tables where table_schema='asset' and table_name='asset_ds_revocation_ledger'")).scalar_one()
    idx = c.execute(text("select indexname from pg_indexes where schemaname='asset' and indexname='uq_ds_cls_single_active'")).scalar_one_or_none()
    ds = c.execute(text("select count(*) from asset.asset_ds_classifications")).scalar_one()
    print(f"POST version={v} vm={vm} rev={rev} uq_idx={'YES' if idx else 'NO'} ds_cls={ds}")
PYEOF

echo "=== drill B end rc_down=$RC_D rc_up=$RC_U $(date -Is) ==="

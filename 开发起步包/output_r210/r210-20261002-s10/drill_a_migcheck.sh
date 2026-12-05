#!/bin/bash
# 阶段1 演练A：一次性空库 data_asset_migcheck 从零 upgrade head → 验证 → DROP
# 凭据不落盘不回显；所有输出写 /opt/data-asset/hotpatch/r210-20261002-s10/drill_a.log
set -uo pipefail
LOG=/opt/data-asset/hotpatch/r210-20261002-s10/drill_a.log
ENVF=/etc/data-asset/backend.env
IMG=data-asset:r210-20261002-s10
DB=data_asset_migcheck
exec > >(tee -a "$LOG") 2>&1
echo "=== drill A start $(date -Is) ==="

U=$(grep '^APP_DB_URL=' "$ENVF" | head -1 | cut -d= -f2-)
APPUSER=$(printf '%s' "$U" | sed -E 's#.*://([^:]+):.*#\1#')
UM=$(printf '%s' "$U" | sed -E "s#(.*[/])[^/]*\$#\1$DB#")
if printf '%s' "$UM" | grep -q "$DB\$"; then :; else echo "FATAL url rewrite failed"; exit 1; fi

echo "[1] create db $DB (owner=appuser, no creds printed)"
su - postgres -c "/usr/local/pgsql/bin/createdb -O '$APPUSER' $DB" || { echo "FATAL createdb"; exit 1; }

echo "[2] alembic upgrade head (new image, one-off container)"
docker run --rm --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" -m alembic -c /app/alembic.ini upgrade head
RC=$?
echo "upgrade rc=$RC"
[ $RC -ne 0 ] && { echo "FATAL upgrade"; su - postgres -c "/usr/local/pgsql/bin/dropdb $DB"; exit 1; }

echo "[3] verify objects in $DB"
docker run --rm -i --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" - <<'PYEOF'
from sqlalchemy import create_engine, text
import os
e = create_engine(os.environ["APP_DB_URL"])
with e.connect() as c:
    ver = c.execute(text("select version_num from public.alembic_version")).scalar_one()
    n = c.execute(text("select count(*) from information_schema.tables where table_schema='asset'")).scalar_one()
    objs = {}
    for t in ["asset_ds_version_members", "asset_ds_revocation_ledger", "asset_quality_runs"]:
        objs[t] = c.execute(text("select count(*) from information_schema.tables where table_schema='asset' and table_name=:t"), {"t": t}).scalar_one()
    idx = c.execute(text("select indexname from pg_indexes where schemaname='asset' and indexname='uq_ds_cls_single_active'")).scalar_one_or_none()
    null_ok = c.execute(text("select is_nullable from information_schema.columns where table_schema='asset' and table_name='asset_ds_grants' and column_name='approved_by'")).scalar_one()
    print(f"MIGCHECK_RESULT version={ver} asset_tables={n} vm={objs['asset_ds_version_members']} rev={objs['asset_ds_revocation_ledger']} qr={objs['asset_quality_runs']} uq_idx={'YES' if idx else 'NO'} grants_approved_by_nullable={null_ok}")
PYEOF
RC2=$?
echo "[4] drop db $DB"
su - postgres -c "/usr/local/pgsql/bin/dropdb $DB" && echo "dropped" || echo "FATAL dropdb"
echo "=== drill A end rc_upgrade=$RC rc_verify=$RC2 $(date -Is) ==="

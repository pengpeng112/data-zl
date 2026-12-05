#!/bin/bash
# 演练A补采：重建 migcheck → upgrade head → 列出 asset 表 → DROP
set -uo pipefail
ENVF=/etc/data-asset/backend.env
IMG=data-asset:r210-20261002-s10
DB=data_asset_migcheck
U=$(grep '^APP_DB_URL=' "$ENVF" | head -1 | cut -d= -f2-)
APPUSER=$(printf '%s' "$U" | sed -E 's#.*://([^:]+):.*#\1#')
UM=$(printf '%s' "$U" | sed -E "s#(.*[/])[^/]*\$#\1$DB#")
su - postgres -c "/usr/local/pgsql/bin/createdb -O '$APPUSER' $DB" || exit 1
docker run --rm --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" -m alembic -c /app/alembic.ini upgrade head >/dev/null 2>&1 || { echo UPGRADE_FAIL; exit 1; }
docker run --rm -i --network host --env-file "$ENVF" -e APP_DB_URL="$UM" \
  --entrypoint python "$IMG" - <<'PYEOF'
from sqlalchemy import create_engine, text
import os
e = create_engine(os.environ["APP_DB_URL"])
with e.connect() as c:
    for (t,) in c.execute(text("select table_name from information_schema.tables where table_schema='asset' order by 1")):
        print("TBL", t)
PYEOF
su - postgres -c "/usr/local/pgsql/bin/dropdb $DB" && echo DROPPED

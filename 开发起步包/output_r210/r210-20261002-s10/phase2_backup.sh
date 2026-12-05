#!/bin/bash
# 阶段2：生产备份 pg_dump（凭据只经环境变量，不回显）
set -euo pipefail
LOG=/opt/data-asset/hotpatch/r210-20261002-s10/phase2_backup.log
ENVF=/etc/data-asset/backend.env
TS=$(date +%Y%m%d)
OUT=/opt/data-asset/backup/data_asset_pre_r210_${TS}.dump
exec > >(tee -a "$LOG") 2>&1
echo "=== phase2 backup start $(date -Is) ==="

U=$(grep '^APP_DB_URL=' "$ENVF" | head -1 | cut -d= -f2-)
PGU=$(printf '%s' "$U" | sed -E 's#.*://([^:]+):([^@]+)@.*#\1#')
PGP=$(printf '%s' "$U" | sed -E 's#.*://([^:]+):([^@]+)@.*#\2#')
export PGPASSWORD="$PGP"
unset U PGP

/usr/local/pgsql/bin/pg_dump -h 127.0.0.1 -U "$PGU" -Fc -d data_asset -f "$OUT"
RC=$?
unset PGPASSWORD
echo "pg_dump rc=$RC"
ls -la "$OUT"
SHA=$(sha256sum "$OUT" | cut -c1-16)
echo "BACKUP_FILE=$OUT"
echo "BACKUP_SHA16=$SHA"
echo "=== phase2 backup end $(date -Is) ==="

#!/usr/bin/env bash
# 209 S2b-A3 修正版：非空 value_domain 检测器 → downgrade 拒绝（CHECK 校验失败）且数据不变
# 上轮失败根因：detector_ref NOT NULL 未提供、controls 空表无 control_id 可选。
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
RUN="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/backend/.venv/Scripts/python.exe"
LOG="$RUN/logs/s2b_a3_fixed.log"
source "$ROOT/tools/dev_env.sh" >/dev/null 2>&1
BASE_URL="${APP_TEST_DB_URL}"
R_URL="${BASE_URL/data_asset_test/data_asset_test_r209a3}"
case "$R_URL" in *data_asset_test_r209a3*) ;; *) echo "URL推导失败"; exit 2;; esac

{
  echo "### S2b-A3(修正) start: $(date -Iseconds)"
  APP_TEST_DB_URL="$BASE_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
admin = os.environ["APP_TEST_DB_URL"].rsplit("/", 1)[0] + "/postgres"
eng = create_engine(admin, isolation_level="AUTOCOMMIT")
with eng.connect() as c:
    c.execute(text('DROP DATABASE IF EXISTS "data_asset_test_r209a3" WITH (FORCE)'))
    c.execute(text('CREATE DATABASE "data_asset_test_r209a3"'))
    print("created data_asset_test_r209a3")
eng.dispose()
PYEOF
  cd "$ROOT/backend"
  APP_ENV=test APP_DB_URL="$R_URL" APP_TEST_DB_URL="$R_URL" \
    ./.venv/Scripts/python.exe -m alembic upgrade head >/dev/null 2>&1
  echo "upgrade exit=$?"

  APP_TEST_DB_URL="$R_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
eng = create_engine(os.environ["APP_TEST_DB_URL"])
with eng.begin() as c:
    cid = c.execute(text(
        "INSERT INTO asset.asset_quality_controls (control_code, title, lifecycle_status) "
        "VALUES ('R209-A3', 'r209往返哨兵清单', 'draft') RETURNING id")).scalar()
    c.execute(text(
        "INSERT INTO asset.asset_quality_control_detectors "
        "(control_id, detector_kind, detector_ref, detector_version, status) "
        "VALUES (:cid, 'value_domain', 'vd:r209a3', '1', 'active')"
    ).bindparams(cid=cid))
    n = c.execute(text("SELECT count(*) FROM asset.asset_quality_control_detectors "
                       "WHERE detector_kind='value_domain'")).scalar()
    print("sentinel value_domain rows:", n)
eng.dispose()
PYEOF
  echo "insert exit=$?"

  echo "-- 期望拒绝：downgrade 一步（CHECK 回旧集不含 value_domain，PG 校验现有行应失败）--"
  APP_ENV=test APP_DB_URL="$R_URL" APP_TEST_DB_URL="$R_URL" \
    ./.venv/Scripts/python.exe -m alembic downgrade c4d5e6f7b8a9 2>&1 | tail -4
  A3_EC=${PIPESTATUS[0]}
  echo "downgrade_exit=$A3_EC (期望非0)"

  APP_TEST_DB_URL="$R_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
eng = create_engine(os.environ["APP_TEST_DB_URL"])
with eng.connect() as c:
    ver = c.execute(text("SELECT version_num FROM public.alembic_version")).scalar()
    n = c.execute(text("SELECT count(*) FROM asset.asset_quality_control_detectors "
                       "WHERE detector_kind='value_domain'")).scalar()
    print("version_after_refused:", ver, "(期望仍为 a9b8c7d6e5f4)")
    print("sentinel_rows_intact:", n, "(期望1)")
eng.dispose()
PYEOF

  # 清理
  APP_TEST_DB_URL="$BASE_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
admin = os.environ["APP_TEST_DB_URL"].rsplit("/", 1)[0] + "/postgres"
eng = create_engine(admin, isolation_level="AUTOCOMMIT")
with eng.connect() as c:
    c.execute(text('DROP DATABASE IF EXISTS "data_asset_test_r209a3" WITH (FORCE)'))
    print("dropped data_asset_test_r209a3")
eng.dispose()
PYEOF
  echo "### S2b-A3(修正) end: $(date -Iseconds)"
} >> "$LOG" 2>&1
echo "A3_FIXED_DONE"

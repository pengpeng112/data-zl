#!/usr/bin/env bash
# 209 S2b/D12/D13: 迁移往返与拒绝证据（独立库，禁止与全量pytest并发）
# 前置：tools/dev_env.sh 隧道已建；本脚本自建 data_asset_test_r209 / r209b 两个独占库，结束即 DROP。
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"   # 仓库根
RUN="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"              # 本run目录
PY="$ROOT/backend/.venv/Scripts/python.exe"
LOG="$RUN/logs/s2b_migration_roundtrip.log"

# 1) 推导隧道与URL（不回显口令）
source "$ROOT/tools/dev_env.sh" >/dev/null 2>&1
BASE_URL="${APP_TEST_DB_URL}"
R209A_URL="${BASE_URL/data_asset_test/data_asset_test_r209}"
R209B_URL="${BASE_URL/data_asset_test/data_asset_test_r209b}"
case "$R209A_URL" in *data_asset_test_r209*) ;; *) echo "URL推导失败"; exit 2;; esac

exec_log() {  # exec_log <标签> <命令...>
  local tag="$1"; shift
  echo "$ $*" | tee -a "$LOG"
  "$@" >>"$LOG" 2>&1
  local ec=$?
  echo "[$tag] exit=$ec" | tee -a "$LOG"
  return $ec
}

{
  echo "### S2b 迁移往返/拒绝（独立库）start: $(date -Iseconds)"

  # 2) 建库（若存在先删——r209* 是本脚本命名空间）
  APP_TEST_DB_URL="$BASE_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
base = os.environ["APP_TEST_DB_URL"]
admin = base.rsplit("/", 1)[0] + "/postgres"
eng = create_engine(admin, isolation_level="AUTOCOMMIT")
with eng.connect() as c:
    for db in ("data_asset_test_r209", "data_asset_test_r209b"):
        c.execute(text(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{db}"'))
        print("created", db)
eng.dispose()
PYEOF
  echo "create_dbs exit=$?"

  cd "$ROOT/backend"

  # ---- 库A：空库→head + 往返 + 拒绝 ----
  echo "== [A1] 空库 upgrade head =="
  APP_ENV=test APP_DB_URL="$R209A_URL" APP_TEST_DB_URL="$R209A_URL" \
    exec_log A1_upgrade ./.venv/Scripts/python.exe -m alembic upgrade head
  APP_ENV=test APP_DB_URL="$R209A_URL" APP_TEST_DB_URL="$R209A_URL" \
    exec_log A1_current ./.venv/Scripts/python.exe -m alembic current

  echo "== [A2] downgrade 一步(c4d5e6f7b8a9) 再 upgrade head（空表往返） =="
  APP_ENV=test APP_DB_URL="$R209A_URL" APP_TEST_DB_URL="$R209A_URL" \
    exec_log A2_down ./.venv/Scripts/python.exe -m alembic downgrade c4d5e6f7b8a9
  APP_ENV=test APP_DB_URL="$R209A_URL" APP_TEST_DB_URL="$R209A_URL" \
    exec_log A2_up ./.venv/Scripts/python.exe -m alembic upgrade head

  echo "== [A3] 非空 value_domain 检测器 → downgrade 必须拒绝（CHECK校验失败）且数据不变 =="
  APP_TEST_DB_URL="$R209A_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
eng = create_engine(os.environ["APP_TEST_DB_URL"])
with eng.begin() as c:
    c.execute(text(
        "INSERT INTO asset.asset_quality_control_detectors "
        "(control_id, detector_kind, name, status) "
        "SELECT control_id, 'value_domain', 'r209往返哨兵', 'draft' "
        "FROM asset.asset_quality_controls LIMIT 1"))
    n = c.execute(text(
        "SELECT count(*) FROM asset.asset_quality_control_detectors "
        "WHERE detector_kind='value_domain'")).scalar()
    print("sentinel rows:", n)
eng.dispose()
PYEOF
  echo "insert_sentinel exit=$?"
  APP_ENV=test APP_DB_URL="$R209A_URL" APP_TEST_DB_URL="$R209A_URL" \
    exec_log A3_down_expect_FAIL ./.venv/Scripts/python.exe -m alembic downgrade c4d5e6f7b8a9
  A3_EC=$?
  echo "A3 expected nonzero, got $A3_EC"

  APP_TEST_DB_URL="$R209A_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
eng = create_engine(os.environ["APP_TEST_DB_URL"])
with eng.connect() as c:
    ver = c.execute(text("SELECT version_num FROM public.alembic_version")).scalar()
    n = c.execute(text(
        "SELECT count(*) FROM asset.asset_quality_control_detectors "
        "WHERE detector_kind='value_domain'")).scalar()
    print("after-refused version:", ver, "sentinel rows intact:", n)
eng.dispose()
PYEOF

  echo "== [A4] 清哨兵后 downgrade 一步成功（空集语义） =="
  APP_TEST_DB_URL="$R209A_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
eng = create_engine(os.environ["APP_TEST_DB_URL"])
with eng.begin() as c:
    c.execute(text("DELETE FROM asset.asset_quality_control_detectors "
                   "WHERE detector_kind='value_domain'"))
eng.dispose()
PYEOF
  APP_ENV=test APP_DB_URL="$R209A_URL" APP_TEST_DB_URL="$R209A_URL" \
    exec_log A4_down ./.venv/Scripts/python.exe -m alembic downgrade c4d5e6f7b8a9

  # ---- 库B：空库→旧head(c4d5e6f7b8a9)→新head（D12 旧版本升级路径） ----
  echo "== [B1] 空库 upgrade 到旧head c4d5e6f7b8a9 =="
  APP_ENV=test APP_DB_URL="$R209B_URL" APP_TEST_DB_URL="$R209B_URL" \
    exec_log B1_old_head ./.venv/Scripts/python.exe -m alembic upgrade c4d5e6f7b8a9
  APP_ENV=test APP_DB_URL="$R209B_URL" APP_TEST_DB_URL="$R209B_URL" \
    exec_log B1_current ./.venv/Scripts/python.exe -m alembic current
  echo "== [B2] 旧head → 新head =="
  APP_ENV=test APP_DB_URL="$R209B_URL" APP_TEST_DB_URL="$R209B_URL" \
    exec_log B2_new_head ./.venv/Scripts/python.exe -m alembic upgrade head
  APP_ENV=test APP_DB_URL="$R209B_URL" APP_TEST_DB_URL="$R209B_URL" \
    exec_log B2_current ./.venv/Scripts/python.exe -m alembic current

  # ---- 清理：DROP 两个本轮自建库 ----
  APP_TEST_DB_URL="$BASE_URL" "$PY" - <<'PYEOF'
import os
from sqlalchemy import create_engine, text
base = os.environ["APP_TEST_DB_URL"]
admin = base.rsplit("/", 1)[0] + "/postgres"
eng = create_engine(admin, isolation_level="AUTOCOMMIT")
with eng.connect() as c:
    for db in ("data_asset_test_r209", "data_asset_test_r209b"):
        c.execute(text(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)'))
        print("dropped", db)
eng.dispose()
PYEOF
  echo "cleanup exit=$?"
  echo "### S2b end: $(date -Iseconds)"
} >> "$LOG" 2>&1
echo "S2B_DONE see $LOG"

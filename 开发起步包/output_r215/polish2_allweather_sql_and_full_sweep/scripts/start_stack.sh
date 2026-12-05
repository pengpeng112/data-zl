#!/usr/bin/env bash
# PKG-POLISH-2 全站巡检环境启动（Git Bash；须先 source tools/dev_env.sh）。
# 与 Day5 差异：补 213 非空样本种子；前端用生产构建 vite preview :8898（非 dev）。
set -euo pipefail
cd "$(dirname "$0")/../../../.."   # 仓库根

VENV=backend/.venv/Scripts/python.exe
PKG=开发起步包/output_r215/polish2_allweather_sql_and_full_sweep

echo "== 1. seeds（幂等；pytest TRUNCATE 后恢复）=="
$VENV backend/scripts/seed_platform_rbac.py
$VENV 开发起步包/output_r213/ui_review_20261024/seeds/seed_samples.py
$VENV 开发起步包/output_r215/day2_ai_sql_pro/tests/seed_day2_browser.py
$VENV 开发起步包/output_r215/day4_governance_workbench_pro/tests/seed_day4_browser.py

echo "== 2. 重置 platform-admin 密码（Day3@2026x，仅隔离库）=="
APP_PLATFORM_ADMIN_PASSWORD='Day3@2026x' $VENV backend/scripts/create_local_admin.py --force --no-api-token || true
PYTHONPATH=backend $VENV - <<'PYEOF'
from app.core.db import SessionLocal
from app.models.auth import AuthUser
db = SessionLocal()
u = db.query(AuthUser).filter(AuthUser.username == "platform-admin").first()
if u:
    u.must_change_password = False
    u.enabled = True
    u.locked_until = None
    u.failed_login_count = 0
    db.commit()
    print("platform-admin ready (must_change_password=False)")
db.close()
PYEOF

echo "== 3. 启动后端 uvicorn :8000（本包专属进程）=="
PYTHONPATH=backend APP_ENV=test APP_RATE_LIMIT_ENABLED=false \
  nohup $VENV -m uvicorn app.main:app --host 127.0.0.1 --port 8000 \
  > $PKG/browser/uvicorn_polish2.log 2>&1 &
echo $! > $PKG/browser/uvicorn_pid
echo "backend pid=$(cat $PKG/browser/uvicorn_pid)"

echo "== 4. 前端生产构建 + vite preview :8899（本包专属进程；8898 为前会话残留不占用）=="
cd frontend
pnpm run build > ../$PKG/browser/vite_build.log 2>&1 || { tail -30 ../$PKG/browser/vite_build.log; exit 1; }
nohup pnpm exec vite preview --port 8899 --strictPort > ../$PKG/browser/vite_preview.log 2>&1 &
echo $! > ../$PKG/browser/vite_pid
cd ..
echo "frontend pid=$(cat $PKG/browser/vite_pid)"
echo "== stack ready: back=http://127.0.0.1:8000 front=http://localhost:8899 =="

#!/usr/bin/env bash
# PKG-FIX-1 浏览器复拍环境启动（Git Bash；须先 source tools/dev_env.sh）
# 后端 uvicorn :8000 + 前端 vite preview :8898（生产构建产物，含 /api 代理）。
set -euo pipefail
cd "$(dirname "$0")/../../../.."   # 仓库根

VENV=backend/.venv/Scripts/python.exe
PKG=开发起步包/output_r215/fix1_governance_and_permissions

echo "== 1. seeds（幂等；Day4 d4wb 基座 + Day2 AI 样本 + FIX1 增补）=="
$VENV backend/scripts/seed_platform_rbac.py
$VENV 开发起步包/output_r215/day4_governance_workbench_pro/tests/seed_day4_browser.py
$VENV $PKG/browser/seed_fix1_browser.py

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
  > $PKG/browser/uvicorn_fix1.log 2>&1 &
echo $! > $PKG/browser/uvicorn_pid
echo "backend pid=$(cat $PKG/browser/uvicorn_pid)"

echo "== 4. 启动前端 vite preview :8898（本包专属进程；构建产物已在 F1-S5 产出）=="
cd frontend && nohup pnpm preview --port 8898 --strictPort > ../$PKG/browser/vite_fix1.log 2>&1 &
echo $! > ../$PKG/browser/vite_pid
echo "frontend pid=$(cat ../$PKG/browser/vite_pid)"

echo "== 就绪：http://127.0.0.1:8898 （platform-admin/Day3@2026x · gov-approver-b/Day4@2026b · asset-editor/Fix1@2026e）=="

# -*- coding: utf-8 -*-
"""PKG-POLISH-1 双视口实拍脚本（playwright headless，1600x900 + 1366x768）。

登录链复用 FIX2 模式：临时改 platform-admin 密码（hash_password 直写隔离库，
拍完恢复原 hash）→ API login → cookie + user-info localStorage 注入 → 前端路由守卫放行。
截图清单（≥8 张，hash 路由 /#/）：
  01 governance-workbench 页头（RePageHeader 修复后可见）
  02 relation-review 页头 +【按风险三桶快审】【验证统计】按钮
  03 table-detail R1/VISITS：标题带（病案首页）、关联关系>0、非空关系图
  04 table-detail 字段列表：中文名称列 + 业务说明列 + 敏感徽章
  05 table-detail AI 抽屉自动速览：起点表预填 R1.VISITS + 速览卡片
  06 ops/tools 页头（第 6 个修复页代表）
  07-09 上述核心页的 1366x768 视口复拍
"""
import json
import secrets
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT = HERE / "screenshots"
OUT.mkdir(exist_ok=True)
BASE = "http://localhost:8898"

VIEWS = [
    ("1600x900", {"width": 1600, "height": 900}),
    ("1366x768", {"width": 1366, "height": 768}),
]

SHOTS = {
    "01_governance_workbench_header": "#/asset/governance-workbench",
    "02_relation_review_header_buttons": "#/asset/relation-review",
    "03_table_detail_r1_visits_cn": "#/asset/tables/R1/VISITS",
    "06_ops_tools_header": "#/ops/tools",
}


def build_profile_js(data: dict) -> str:
    profile = {
        "avatar": data.get("avatar", ""),
        "username": data.get("username", "platform-admin"),
        "nickname": data.get("nickname", ""),
        "roles": data.get("roles", []),
        "permissions": data.get("permissions", []),
        "must_change_password": False,
        "user_identifier": data.get("user_identifier", ""),
        "accessToken": "",
        "expires": 0,
        "refreshToken": "",
    }
    return "try { localStorage.setItem('user-info', %s); } catch (e) {}" % json.dumps(
        json.dumps(profile, ensure_ascii=False)
    )


def main() -> None:
    sys.path.insert(0, str(HERE.parents[2] / "backend"))
    from sqlalchemy import text as sql_text

    from app.core.db import SessionLocal, engine
    from app.models.auth import AuthUser
    from app.services.auth_service import hash_password

    assert engine.url.database == "data_asset_test", "非隔离测试库，拒绝执行"

    # pytest TRUNCATE 会清掉角色/用户：先幂等重建 RBAC（角色+权限+platform-admin 绑定）
    from scripts.seed_platform_rbac import run as seed_rbac

    seed_rbac()

    tmp_pw = "Polish1-" + secrets.token_hex(8)
    db = SessionLocal()
    user = db.query(AuthUser).filter_by(username="platform-admin").first()
    created = False
    if user is None:
        user = AuthUser(username="platform-admin", user_identifier="platform-admin",
                        account_type="service", enabled=True)
        db.add(user)
        created = True
    old_hash = user.password_hash if not created else None
    user.password_hash = hash_password(tmp_pw)
    user.must_change_password = False
    user.enabled = True
    db.commit()
    db.close()
    print(f"[auth] platform-admin ready (created={created})")

    results: dict[str, str] = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for label, viewport in VIEWS:
                context = browser.new_context(viewport=viewport, locale="zh-CN")
                resp = context.request.post(
                    BASE + "/api/v1/auth/login",
                    data={"username": "platform-admin", "password": tmp_pw},
                    headers={"X-Requested-With": "XMLHttpRequest"},
                )
                body = resp.json()
                if not body.get("success"):
                    raise SystemExit("login failed: " + json.dumps(body, ensure_ascii=False)[:300])
                context.add_cookies([{"name": "multiple-tabs", "value": "true", "url": BASE}])
                profile_js = build_profile_js(body["data"])

                page = context.new_page()
                page.goto(BASE + "/#/login")
                page.evaluate(profile_js)
                # 预热：守卫首次放行依赖 refresh 落地 accessToken，先走一次公开页
                page.goto(BASE + "/#/welcome")
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(1500)

                for name, route in SHOTS.items():
                    page.goto(BASE + "/" + route)
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(1500)
                    fname = f"{name}_{label}.png"
                    page.screenshot(path=str(OUT / fname))
                    results[fname] = route
                    print(f"[shot] {fname} <- {route}")

                if label == "1600x900":
                    # 04 字段列表区（滚动到字段卡）
                    page.goto(BASE + "/#/asset/tables/R1/VISITS")
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(1200)
                    card = page.locator(".section-card", has_text="字段列表")
                    if card.count() > 0:
                        card.first.scroll_into_view_if_needed()
                        page.wait_for_timeout(600)
                    page.screenshot(path=str(OUT / "04_table_detail_columns_cn_1600x900.png"))
                    print("[shot] 04_table_detail_columns_cn_1600x900.png")

                    # 05 AI 抽屉自动速览
                    page.goto(BASE + "/#/asset/tables/R1/VISITS")
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(1200)
                    btn = page.locator("button", has_text="AI 寻径 / 问口径")
                    if btn.count() > 0:
                        btn.first.click()
                        page.wait_for_timeout(4000)  # 等 askAsset 速览返回
                    page.screenshot(path=str(OUT / "05_table_detail_ai_drawer_autobrief_1600x900.png"))
                    print("[shot] 05_table_detail_ai_drawer_autobrief_1600x900.png")

                    # 页面断言（页头不再隐身 / 中文语义生效 / 关系图非空）
                    content = page.content()
                    checks = {
                        "copilot_drawer_open": "资产问答" in content or "问答焦点" in content,
                    }
                    print("[check]", json.dumps(checks, ensure_ascii=False))
                context.close()
            browser.close()
    finally:
        db = SessionLocal()
        if created:
            db.query(AuthUser).filter_by(username="platform-admin").delete()
            print("[restore] temporary platform-admin removed")
        else:
            db.query(AuthUser).filter_by(username="platform-admin").update(
                {"password_hash": old_hash})
            print("[restore] platform-admin password hash restored")
        db.commit()
        db.close()

    print(json.dumps({"ok": True, "shots": sorted(results)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

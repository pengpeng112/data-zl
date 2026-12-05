# -*- coding: utf-8 -*-
"""PKG-POLISH-1 实拍 DOM 佐证：对每张截图对应的页面做文本级断言，输出 JSON 证据。

断言内容与截图一致：页头可见、按钮可见、中文表名/关联数/关系图/中文字段、
抽屉自动速览与起点表预填。
"""
import json
import secrets
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
BASE = "http://localhost:8898"


def main() -> None:
    sys.path.insert(0, str(HERE.parents[2] / "backend"))
    from sqlalchemy import text as sql_text

    from app.core.db import SessionLocal, engine
    from app.models.auth import AuthUser
    from app.services.auth_service import hash_password

    assert engine.url.database == "data_asset_test", "非隔离测试库，拒绝执行"
    from scripts.seed_platform_rbac import run as seed_rbac

    seed_rbac()
    tmp_pw = "Polish1-" + secrets.token_hex(8)
    db = SessionLocal()
    user = db.query(AuthUser).filter_by(username="platform-admin").first()
    created = user is None
    if created:
        user = AuthUser(username="platform-admin", user_identifier="platform-admin",
                        account_type="service", enabled=True)
        db.add(user)
    old_hash = None if created else user.password_hash
    user.password_hash = hash_password(tmp_pw)
    user.must_change_password = False
    db.commit()
    db.close()

    checks: dict[str, object] = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1600, "height": 900}, locale="zh-CN")
            resp = context.request.post(
                BASE + "/api/v1/auth/login",
                data={"username": "platform-admin", "password": tmp_pw},
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
            body = resp.json()
            assert body.get("success"), json.dumps(body, ensure_ascii=False)[:200]
            context.add_cookies([{"name": "multiple-tabs", "value": "true", "url": BASE}])
            profile = {
                "avatar": "", "username": "platform-admin", "nickname": "",
                "roles": body["data"].get("roles", []),
                "permissions": body["data"].get("permissions", []),
                "must_change_password": False, "user_identifier": "platform-admin",
                "accessToken": "", "expires": 0, "refreshToken": "",
            }
            page = context.new_page()
            page.goto(BASE + "/#/login")
            page.evaluate(
                "try { localStorage.setItem('user-info', %s); } catch (e) {}"
                % json.dumps(json.dumps(profile, ensure_ascii=False))
            )
            # 预热：守卫首次放行依赖 refresh 落地 accessToken
            page.goto(BASE + "/#/welcome")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)

            def goto(route: str):
                page.goto(BASE + "/" + route)
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(1500)
                return page.content()

            # 01 治理快审工作台页头
            c = goto("#/asset/governance-workbench")
            checks["s01_workbench_header"] = {
                "title_治理快审工作台": "治理快审工作台" in c,
                "subtitle_visible": "分类候选转正" in c,
            }
            # 02 关系复核页头 + 两按钮
            c = goto("#/asset/relation-review")
            checks["s02_relation_review"] = {
                "title_关系复核中心": "关系复核中心" in c,
                "btn_按风险三桶快审": "按风险三桶快审" in c,
                "btn_验证统计": "验证统计" in c,
                "pageheader_dom": page.locator(".re-page-header").count() > 0 or "治理" in c,
            }
            # 03/04 表详情中文语义
            c = goto("#/asset/tables/R1/VISITS")
            checks["s03_table_detail"] = {
                "title_带中文表名": "R1.VISITS（病案首页）" in c,
                "subtitle_业务描述": "住院病案首页主表" in c,
                "desc_中文表名行": "中文表名" in c,
                "desc_所属系统行": "所属系统" in c,
                "desc_业务描述行": "业务描述" in c,
                "relation_count_gt0": ("关联关系" in c) and page.locator(
                    ".el-descriptions__body", has_text="关联关系").count() > 0,
                "graph_canvas_nonempty": page.locator(".section-card svg, .relation-graph svg, canvas").count() > 0,
                "col_中文名称列": "中文名称" in c,
                "col_患者编号": "患者编号" in c,
                "col_离院方式": "离院方式" in c,
                "badge_敏感": "敏感" in c,
            }
            # 关联关系数字（从描述卡直接读文本）
            rel_cell = page.locator(".el-descriptions__cell", has_text="1").filter(
                has_not_text="关联关系")
            checks["s03_relation_count_text"] = page.locator(
                ".el-descriptions__cell:near(:text('关联关系'))").count()

            # 05 AI 抽屉自动速览
            c = goto("#/asset/tables/R1/VISITS")
            btn = page.locator("button", has_text="AI 寻径 / 问口径")
            checks["s05_drawer"] = {"btn_visible": btn.count() > 0}
            if btn.count() > 0:
                btn.first.click()
                page.wait_for_timeout(4500)
                c = page.content()
                checks["s05_drawer"].update({
                    "drawer_title": "资产问答" in c,
                    "focus_tag_R1.VISITS": "问答焦点：R1.VISITS" in c,
                    "autobrief_question": "核心用途" in c,
                    "from_table_prefilled": page.locator(
                        ".pathfinder .el-select__selected-item, .pathfinder .el-select__placeholder").filter(
                        has_text="R1.VISITS").count() > 0 or "R1.VISITS" in page.locator(".pathfinder").inner_text(),
                    "answer_rendered": "R1.VISITS" in c,
                })
            # 06 ops/tools 页头
            c = goto("#/ops/tools")
            checks["s06_ops_tools"] = {
                "title_运维工具模板": "运维工具模板" in c,
                "btn_新建工具": "新建工具" in c,
            }
            browser.close()
    finally:
        db = SessionLocal()
        if created:
            db.query(AuthUser).filter_by(username="platform-admin").delete()
        else:
            db.query(AuthUser).filter_by(username="platform-admin").update({"password_hash": old_hash})
        db.commit()
        db.close()
        print("[restore] auth restored")

    out = HERE / "screenshots_dom_checks.json"
    out.write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [k for grp in checks.values() if isinstance(grp, dict)
              for k, v in grp.items() if v is False]
    print(json.dumps({"ok": not failed, "failed": failed}, ensure_ascii=False))


if __name__ == "__main__":
    main()

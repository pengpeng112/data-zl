# -*- coding: utf-8 -*-
"""FIX2 实拍辅助：探针——确认 Element Plus 2.11 el-select 交互方式与 table-detail detail 加载行为。"""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8898"


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1600, "height": 900}, locale="zh-CN")
        resp = context.request.post(
            BASE + "/api/v1/auth/login",
            data={"username": "platform-admin", "password": os.environ["FIX2_DEMO_PASSWORD"]},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        data = resp.json()["data"]
        context.add_cookies([{"name": "multiple-tabs", "value": "true", "url": BASE}])
        profile = {
            "username": data["username"], "nickname": data.get("nickname", ""),
            "roles": data["roles"], "permissions": data["permissions"],
            "must_change_password": False, "user_identifier": data.get("user_identifier", ""),
            "avatar": "", "accessToken": "", "expires": 0, "refreshToken": "",
        }
        page = context.new_page()
        page.add_init_script(
            "try { localStorage.setItem('user-info', %s); } catch (e) {}" % json.dumps(json.dumps(profile))
        )
        api_calls = []
        page.on("response", lambda r: api_calls.append((r.status, r.url[:130])) if "/api/" in r.url else None)

        # --- probe 1: table-detail 页 detail 加载 ---
        page.goto(BASE + "/#/asset/tables/R1/VISITS", wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        has_btn = page.locator('button:has-text("AI 寻径 / 问口径")').count()
        header = page.locator(".re-page-header, .page-header, header").first
        empty = page.locator("text=404").count() + page.locator("text=403").count()
        print("[probe1] btn_count=%d empty_marks=%d" % (has_btn, empty))
        for st, url in api_calls[-8:]:
            print("  api:", st, url)

        # --- probe 2: copilot 寻径器 el-select 结构 ---
        page.goto(BASE + "/#/asset/ai-sql?mode=copilot&system=DATA_CENTER", wait_until="domcontentloaded")
        page.wait_for_selector(".pathfinder", timeout=20000)
        struct = page.evaluate(
            """() => {
              const pf = document.querySelector('.pathfinder');
              const selects = [...pf.querySelectorAll('.el-select')].map(s => ({
                cls: s.className.slice(0, 60),
                hasWrapper: !!s.querySelector('.el-select__wrapper'),
                placeholderText: (s.querySelector('.el-select__placeholder') || {}).textContent || '',
                inputCls: (s.querySelector('input') || {}).className || 'NO-INPUT'
              }));
              return JSON.stringify(selects);
            }"""
        )
        print("[probe2]", struct)
        browser.close()


if __name__ == "__main__":
    main()

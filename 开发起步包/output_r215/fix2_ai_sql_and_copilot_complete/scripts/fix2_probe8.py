# -*- coding: utf-8 -*-
"""probe8: 看 copilot 页 .pf-row 实际 DOM 子结构，定位寻径器 select 选择器失配原因。"""
import json
import os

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
        page.goto(BASE + "/#/asset/ai-sql?mode=copilot&system=DATA_CENTER", wait_until="domcontentloaded")
        page.wait_for_selector(".pf-title", timeout=20000)
        page.wait_for_timeout(1000)

        info = page.evaluate(
            """() => {
                const row = document.querySelector('.pf-row');
                if (!row) return {row: null};
                const kids = [...row.children].map(c => ({
                    tag: c.tagName, cls: (c.className || '').toString().slice(0, 80),
                    childCnt: c.children.length,
                }));
                const selects = [...row.querySelectorAll('.el-select')].map(s => ({
                    cls: (s.className || '').toString().slice(0, 80),
                    hasWrapper: !!s.querySelector('.el-select__wrapper'),
                    isDirectChild: s.parentElement === row,
                }));
                return {
                    rowChildren: kids,
                    selects,
                    nth1: !!document.querySelector('.pf-row > .pf-select:nth-child(1)'),
                    nthof1: !!document.querySelector('.pf-row > .pf-select:nth-of-type(1)'),
                };
            }"""
        )
        print(json.dumps(info, ensure_ascii=False, indent=1))
        browser.close()


if __name__ == "__main__":
    main()

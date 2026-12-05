# -*- coding: utf-8 -*-
"""FIX2 探针 2：定位 table-detail「AI 寻径 / 问口径」按钮未渲染的原因。"""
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
        perms = data["permissions"]
        print("[perm] ai.context.read in permissions:", "ai.context.read" in perms)
        print("[perm] count:", len(perms), "sample:", perms[:8])
        context.add_cookies([{"name": "multiple-tabs", "value": "true", "url": BASE}])
        profile = {
            "username": data["username"], "nickname": data.get("nickname", ""),
            "roles": data["roles"], "permissions": perms,
            "must_change_password": False, "user_identifier": data.get("user_identifier", ""),
            "avatar": "", "accessToken": "", "expires": 0, "refreshToken": "",
        }
        page = context.new_page()
        page.add_init_script(
            "try { localStorage.setItem('user-info', %s); } catch (e) {}" % json.dumps(json.dumps(profile))
        )
        page.goto(BASE + "/#/asset/tables/R1/VISITS", wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        info = page.evaluate(
            """() => {
              const h = document.querySelector('.re-page-header') || document.querySelector('main');
              const buttons = h ? [...h.querySelectorAll('button')].map(b => b.textContent.trim()) : [];
              const headerHtml = h ? h.outerHTML.slice(0, 600) : 'NO-HEADER';
              const stored = localStorage.getItem('user-info');
              return JSON.stringify({buttons, headerHtml, stored: stored ? stored.slice(0, 300) : null});
            }"""
        )
        print("[page]", info)
        browser.close()


if __name__ == "__main__":
    main()

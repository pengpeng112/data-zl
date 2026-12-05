# -*- coding: utf-8 -*-
"""FIX2 探针 3：直接 dump 页面骨架，看 table-detail 实际渲染到什么。"""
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
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)[:300]))
        page.on(
            "console",
            lambda m: errors.append("console." + m.type + ": " + m.text[:200]) if m.type in ("error",) else None,
        )
        page.add_init_script(
            "try { localStorage.setItem('user-info', %s); } catch (e) {}" % json.dumps(json.dumps(profile))
        )
        page.goto(BASE + "/#/asset/tables/R1/VISITS", wait_until="domcontentloaded")
        page.wait_for_timeout(7000)
        dump = page.evaluate(
            """() => JSON.stringify({
              url: location.hash,
              bodyLen: document.body.innerHTML.length,
              bodyHead: document.body.innerHTML.slice(0, 400).replace(/\\s+/g, ' '),
              buttonCount: document.querySelectorAll('button').length,
              firstButtons: [...document.querySelectorAll('button')].slice(0, 12).map(b => b.textContent.trim()),
            })"""
        )
        print("[dump]", dump)
        print("[errors]", json.dumps(errors[:6], ensure_ascii=False))
        browser.close()


if __name__ == "__main__":
    main()

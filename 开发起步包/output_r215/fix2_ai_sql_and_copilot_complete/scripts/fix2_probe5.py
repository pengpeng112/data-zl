# -*- coding: utf-8 -*-
"""FIX2 探针 5：截 table-detail 页 headless 实况图，直观定位内容区状态。"""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8898"
OUT = Path(__file__).resolve().parent.parent / "screenshots" / "probe_detail_state.png"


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
        page.goto(BASE + "/#/asset/tables/R1/VISITS", wait_until="domcontentloaded")
        page.wait_for_timeout(7000)
        page.screenshot(path=str(OUT))
        print("[saved]", OUT)
        browser.close()


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""FIX2 探针 4：GET /api/v1/tables/R1/VISITS 响应体结构（跨系统重复表时 detail 是否为空）。"""
import json
import os

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8898"


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="zh-CN")
        resp = context.request.post(
            BASE + "/api/v1/auth/login",
            data={"username": "platform-admin", "password": os.environ["FIX2_DEMO_PASSWORD"]},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        print("[login]", resp.status)
        token = resp.json()["data"]["accessToken"]
        auth = {"Authorization": "Bearer " + token}
        detail = context.request.get(BASE + "/api/v1/tables/R1/VISITS", headers=auth)
        print("[detail]", detail.status)
        text = detail.text()
        print("[detail body head]", text[:700])
        browser.close()


if __name__ == "__main__":
    main()

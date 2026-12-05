# -*- coding: utf-8 -*-
"""probe7: dump table-detail 页根元素 outerHTML 头部，确认 RePageHeader 是否真不在 DOM。

复用登录注入样板（context.request.post login → multiple-tabs cookie → user-info localStorage）。
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

FRONT = "http://localhost:8898"
USER = "platform-admin"
PASS = os.environ.get("FIX2_DEMO_PASSWORD", "Fix2@2026x")

PROFILE = {
    "roles": ["platform_admin"],
    "permissions": [
        "ai.context.read", "asset.annotation", "asset.table.view", "asset.graph.view",
        "asset.quality.read", "asset.query.read", "asset.query.execute", "ai.tool.read",
    ],
    "username": USER,
    "nickname": USER,
    "user_identifier": USER,
    "must_change_password": False,
    "avatar": "",
    "accessToken": "",
    "expires": 0,
    "refreshToken": "",
}


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1600, "height": 900})
        page = ctx.new_page()

        # 登录（refresh cookie 自动入 jar）——沿用已验证的 data= 样板
        resp = ctx.request.post(
            FRONT + "/api/v1/auth/login",
            data={"username": USER, "password": PASS},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        print("LOGIN:", resp.status)
        if resp.status != 200:
            print("login body:", resp.text()[:200])
            sys.exit(1)
        data = resp.json()["data"]

        ctx.add_cookies([
            {"name": "multiple-tabs", "value": "true", "url": FRONT},
        ])
        profile = dict(PROFILE)
        profile.update({
            "username": data["username"],
            "nickname": data.get("nickname", ""),
            "roles": data["roles"],
            "permissions": data["permissions"],
            "user_identifier": data.get("user_identifier", ""),
        })
        page.add_init_script(
            "try { localStorage.setItem('user-info', %s); } catch (e) {}" % json.dumps(json.dumps(profile))
        )

        page.goto(FRONT + "/#/asset/tables/R1/VISITS", wait_until="domcontentloaded")
        page.wait_for_timeout(6000)

        # 1) 根元素 outerHTML 头部
        root_html = page.evaluate(
            """() => {
                const el = document.querySelector('.app-main') || document.body;
                return el.innerHTML.slice(0, 3000);
            }"""
        )
        print("=== APP-MAIN innerHTML head (3000 chars) ===")
        print(root_html)

        # 2) 页头组件存在性
        for sel in [".re-page-header", ".page-header", ".el-page-header", "h2", "h3"]:
            cnt = page.evaluate(
                "(s) => document.querySelectorAll(s).length", sel
            )
            print(f"selector {sel!r}: {cnt}")

        # 3) 所有带'寻径/问口径/返回/编辑'字样元素
        probes = page.evaluate(
            """() => {
                const out = [];
                const walk = (el) => {
                    for (const child of el.children) {
                        const t = (child.textContent || '').trim();
                        if (t && t.length < 30 && /寻径|问口径|返回表|编辑注释/.test(t)) {
                            out.push({tag: child.tagName, cls: child.className, text: t});
                        }
                        walk(child);
                    }
                };
                walk(document.body);
                return out.slice(0, 20);
            }"""
        )
        print("=== text probes ===")
        print(json.dumps(probes, ensure_ascii=False, indent=1))

        # 4) descriptions 卡片位置
        desc_probe = page.evaluate(
            """() => {
                const cards = [...document.querySelectorAll('.el-card')];
                return cards.map(c => ({
                    header: (c.querySelector('.el-card__header')?.textContent || '').trim().slice(0, 40),
                    hasDetail: !!c.querySelector('.el-descriptions'),
                    firstText: (c.textContent || '').trim().slice(0, 60),
                }));
            }"""
        )
        print("=== cards ===")
        print(json.dumps(desc_probe, ensure_ascii=False, indent=1))

        browser.close()


if __name__ == "__main__":
    main()

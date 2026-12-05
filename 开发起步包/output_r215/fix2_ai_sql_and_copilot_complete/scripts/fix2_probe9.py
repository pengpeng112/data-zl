# -*- coding: utf-8 -*-
"""probe9: 复现寻径器起点表选择序列，dump 全部 el-select-dropdown 的可见性与选项文本。"""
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

        page.click(".pf-row > .pf-select:nth-of-type(1) .el-select__wrapper")
        page.fill(".pf-row > .pf-select:nth-of-type(1) input.el-select__input", "VISITS")
        page.wait_for_timeout(1500)

        # 抓取请求参数：getTables 的 system_code
        reqs = page.evaluate(
            """() => (window.__pf_reqs = window.__pf_reqs || []).length"""
        )
        info = page.evaluate(
            """() => {
                const dds = [...document.querySelectorAll('.el-select-dropdown')];
                return dds.map(d => {
                    const r = d.getBoundingClientRect();
                    const st = getComputedStyle(d);
                    return {
                        cls: d.className.slice(0, 60),
                        rect: [Math.round(r.width), Math.round(r.height)],
                        display: st.display,
                        visibility: st.visibility,
                        items: [...d.querySelectorAll('.el-select-dropdown__item')].slice(0, 8).map(i => (i.textContent || '').trim().slice(0, 40)),
                    };
                });
            }"""
        )
        print(json.dumps(info, ensure_ascii=False, indent=1))
        browser.close()


if __name__ == "__main__":
    main()

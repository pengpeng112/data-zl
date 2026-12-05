# -*- coding: utf-8 -*-
"""probe10: 分步复现寻径器键盘选表序列，逐步 dump 选择值/按钮态/下拉项。"""
import json
import os

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8898"


def dump_state(page, tag):
    info = page.evaluate(
        """() => {
            const sels = [...document.querySelectorAll('.pf-row > .pf-select')];
            const btn = [...document.querySelectorAll('.pf-row button')].find(b => (b.textContent||'').includes('查找最短路径'));
            const dds = [...document.querySelectorAll('.el-select-dropdown')].map(d => {
                const r = d.getBoundingClientRect();
                return {
                    w: Math.round(r.width), h: Math.round(r.height),
                    items: [...d.querySelectorAll('.el-select-dropdown__item')].slice(0,4).map(i => (i.textContent||'').trim().slice(0,30)),
                    hovered: [...d.querySelectorAll('.el-select-dropdown__item.is-hovering, .el-select-dropdown__item.hover')].map(i => (i.textContent||'').trim().slice(0,30)),
                };
            });
            return {
                placeholders: sels.map(s => (s.querySelector('.el-select__placeholder')||{}).textContent || ''),
                selectedTags: sels.map(s => [...s.querySelectorAll('.el-tag')].map(t=>(t.textContent||'').trim().slice(0,30))),
                btnDisabled: btn ? btn.disabled : null,
                dropdowns: dds,
            };
        }"""
    )
    print(f"--- {tag} ---")
    print(json.dumps(info, ensure_ascii=False))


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
        page.wait_for_timeout(1200)
        dump_state(page, "initial")

        page.click(".pf-row > .pf-select:nth-of-type(1) .el-select__wrapper")
        page.wait_for_timeout(400)
        dump_state(page, "after wrapper click #1")
        page.fill(".pf-row > .pf-select:nth-of-type(1) input.el-select__input", "VISITS")
        page.wait_for_timeout(1200)
        dump_state(page, "after fill VISITS")

        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(300)
        dump_state(page, "after ArrowDown")
        page.keyboard.press("Enter")
        page.wait_for_timeout(800)
        dump_state(page, "after Enter")

        # ---- 终点表完整序列 ----
        page.click(".pf-row > .pf-select:nth-of-type(2) .el-select__wrapper")
        page.wait_for_timeout(400)
        dump_state(page, "after wrapper click #2")
        page.fill(".pf-row > .pf-select:nth-of-type(2) input.el-select__input", "EXAM_REPORT")
        page.wait_for_timeout(1200)
        dump_state(page, "after fill EXAM_REPORT")
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(300)
        dump_state(page, "after ArrowDown #2")
        page.keyboard.press("Enter")
        page.wait_for_timeout(800)
        dump_state(page, "after Enter #2")

        # ---- 查找按钮 ----
        reqs: list = []
        page.on("response", lambda r: reqs.append((r.status, r.url, r.text()[:600])) if "/api/v1/ai/tools/dispatch" in r.url else None)
        try:
            page.click('button:has-text("查找最短路径")', timeout=8000)
            page.wait_for_timeout(4000)
            pf_html = page.evaluate(
                """() => {
                    const pf = document.querySelector('.pathfinder');
                    return pf ? pf.innerHTML.slice(0, 2500) : 'NO .pathfinder';
                }"""
            )
            print("=== pathfinder innerHTML after find ===")
            print(pf_html)
        except Exception as exc:
            print("FIND FAIL:", type(exc).__name__, str(exc)[:300])
            dump_state(page, "find failure state")
        for st, url, body in reqs:
            print("DISPATCH RESP:", st, url)
            print("  body:", body[:500])
        errs = page.evaluate(
            "() => (window.__errs = window.__errs || [])"
        )
        browser.close()


if __name__ == "__main__":
    main()

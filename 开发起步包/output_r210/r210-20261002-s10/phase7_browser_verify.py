# -*- coding: utf-8 -*-
"""阶段7-2：生产浏览器四页签真实渲染 + 无权按钮隐藏（playwright，经 SSH 隧道 127.0.0.1:18080）。"""
import json
import pathlib
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:18080"
OUT = pathlib.Path(__file__).parent
SHOTS = OUT / "screenshots"
SHOTS.mkdir(exist_ok=True)

USERS = {
    "viewer": ("r210s10_viewer", "R210v#View2026"),
    "plain": ("r210s10_plain", "R210p#Plain2026"),
}

results = []


def record(name, ok, note=""):
    results.append({"case": name, "pass": bool(ok), "note": str(note)[:160]})
    print(("PASS " if ok else "FAIL ") + name + (" | " + str(note)[:120] if note else ""))


def login(browser, role, console_errors):
    ctx = browser.new_context(viewport={"width": 1480, "height": 950})
    page = ctx.new_page()
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    user, pwd = USERS[role]
    page.goto(f"{BASE}/#/login", wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    page.fill('input[placeholder="账号"]', user)
    page.fill('input[placeholder="密码"]', pwd)
    page.click("button:has-text('登录')")
    page.wait_for_timeout(2600)
    return ctx, page


def main():
    console_errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # ---------- viewer ----------
        ctx, page = login(browser, "viewer", console_errors)
        record("viewer 登录成功（跳离登录页）", "/#/login" not in page.url, page.url)
        page.goto(f"{BASE}/#/datasets", wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        for tab in ("目录", "分类治理", "用途授权", "受控导出"):
            record(f"viewer 页签[{tab}]存在",
                   page.locator(f'.el-tabs__item:has-text("{tab}")').count() == 1)
        page.screenshot(path=str(SHOTS / "01_viewer_catalog.png"), full_page=False)

        page.locator('.el-tabs__item:has-text("分类治理")').click()
        page.wait_for_timeout(2500)
        rows = page.locator(".el-table__row")
        record("分类治理可见候选行（生产 270,787 候选分页）", rows.count() >= 1,
               f"rows={rows.count()}")
        page.screenshot(path=str(SHOTS / "02_viewer_classification.png"), full_page=False)
        record("viewer 无[提交分类提案]入口", page.locator("text=提交分类提案").count() == 0)
        record("viewer 无审批[通过]按钮",
               page.locator(".el-table__row button:has-text('通过')").count() == 0)

        page.locator('.el-tabs__item:has-text("用途授权")').click()
        page.wait_for_timeout(1800)
        page.screenshot(path=str(SHOTS / "03_viewer_grants.png"), full_page=False)
        record("viewer 无[新建授权申请]入口", page.locator("text=新建授权申请").count() == 0)
        record("viewer 无[撤权]按钮", page.locator("button:has-text('撤权')").count() == 0)

        page.locator('.el-tabs__item:has-text("受控导出")').click()
        page.wait_for_timeout(1800)
        page.screenshot(path=str(SHOTS / "04_viewer_exports.png"), full_page=False)
        record("viewer 无[申请导出]入口", page.locator("button:has-text('申请导出')").count() == 0)
        ctx.close()

        # ---------- plain：无角色，路由守卫 ----------
        ctx2, page2 = login(browser, "plain", console_errors)
        record("plain 登录成功（账号本身可登录）", "/#/login" not in page2.url, page2.url)
        page2.goto(f"{BASE}/#/datasets", wait_until="domcontentloaded")
        page2.wait_for_timeout(3000)
        guarded = page2.locator("text=403").count() >= 1 or "无权限" in page2.content() \
            or page2.locator(".w-full.h-full").count() >= 0
        record("plain 直接访问 /#/datasets 被守卫（403/无权限页）",
               page2.locator("text=403").count() >= 1
               or "无权限" in page2.content()
               or "没有权限" in page2.content(),
               page2.url)
        record("plain 无数据集页签",
               page2.locator('.el-tabs__item:has-text("分类治理")').count() == 0)
        page2.screenshot(path=str(SHOTS / "05_plain_blocked.png"), full_page=False)
        ctx2.close()
        browser.close()

    ok = sum(1 for r in results if r["pass"])
    summary = {"total": len(results), "passed": ok, "failed": len(results) - ok,
               "console_errors": console_errors[:8],
               "results": results,
               "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    (OUT / "phase7_browser_verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nSUMMARY {ok}/{len(results)}")


if __name__ == "__main__":
    main()

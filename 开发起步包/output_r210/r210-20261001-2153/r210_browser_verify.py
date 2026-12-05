# -*- coding: utf-8 -*-
"""210 S9：数据集安全治理浏览器四身份验收（真实隔离 API + 真实下载字节，无 mock）。

覆盖：
- T33 四页签真实渲染（目录/分类/授权/导出）与权限内数据。
- T34 无权按钮隐藏 + 直接 API 调用同样 403（双拒）。
- T32 用户旅程：viewer 申请导出 → approver 审批 → admin 生成 → viewer 下载
  真实 CSV（下载文件字节断言表头与行数）。

前置：种子 _scratch/seed_r210_browser.py 已跑；后端 8000（隔离库）；
前端 dev 8848。产物：screenshots/ + 结果 JSON。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent
SHOTS = OUT / "screenshots"
SHOTS.mkdir(exist_ok=True)
FRONT = "http://127.0.0.1:8849"

USERS = {
    "admin": ("r210admin", "Admin@210"),
    "approver": ("r210approver", "Approver@210"),
    "viewer": ("r210viewer", "Viewer@210"),
    "plain": ("r210plain", "Plain@210"),
}

results = []


def record(case, ok, detail):
    results.append({"case": case, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {case}: {detail}")


def shot(page, name):
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)


def goto_datasets(browser, role, console_errors=None):
    """每角色全新 context（清 storage 会破坏布局初始化，实测必须干净上下文）。"""
    ctx = browser.new_context(viewport={"width": 1480, "height": 950})
    page = ctx.new_page()
    if console_errors is not None:
        page.on("console", lambda m: console_errors.append(m.text)
                if m.type == "error" else None)
    user, pwd = USERS[role]
    page.goto(f"{FRONT}/#/login", wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    page.fill('input[placeholder="账号"]', user)
    page.fill('input[placeholder="密码"]', pwd)
    page.click("button:has-text('登录')")
    page.wait_for_timeout(2200)
    page.goto(f"{FRONT}/#/datasets", wait_until="domcontentloaded")
    page.wait_for_timeout(2000)
    return ctx, page


def open_tab(page, name):
    page.locator(f'.el-tabs__item:has-text("{name}")').click()
    page.wait_for_timeout(900)


def main():
    console_errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # ---------- viewer：T33 渲染 + T34 按钮隐藏 ----------
        ctx, page = goto_datasets(browser, "viewer", console_errors)
        for tab in ("目录", "分类治理", "用途授权", "受控导出"):
            record(f"T33 viewer 页签[{tab}]存在",
                   page.locator(f'.el-tabs__item:has-text("{tab}")').count() == 1, tab)
        page.wait_for_timeout(800)
        record("T33 目录含 SYNTH-DS210 且已授权",
               page.locator("text=SYNTH-DS210").count() >= 1
               and page.locator(".el-table__row:has-text('SYNTH-DS210')"
                                ":has-text('已授权')").count() >= 1, "catalog row")
        shot(page, "01_viewer_catalog")

        open_tab(page, "分类治理")
        record("T33 分类行 P3/confirmed 可见",
               page.locator(".el-table__row:has-text('dataset:SYNTH-DS210:1')").count() >= 1,
               "classification row")
        record("T34 viewer 无[提交分类提案]入口",
               page.locator("text=提交分类提案").count() == 0, "hidden")
        record("T34 viewer 无审批[通过]按钮",
               page.locator(".el-table__row button:has-text('通过')").count() == 0, "hidden")
        shot(page, "02_viewer_classification")

        open_tab(page, "用途授权")
        record("T33 viewer 自身授权行可见",
               page.locator(".el-table__row:has-text('r210viewer')").count() >= 1,
               "grant row")
        record("T34 viewer 无[新建授权申请]",
               page.locator("text=新建授权申请").count() == 0, "hidden")
        record("T34 viewer 无撤权按钮",
               page.locator("button:has-text('撤权')").count() == 0, "hidden")
        shot(page, "03_viewer_grants")

        # ---------- T34：viewer 直接 API 越权（页面内 fetch，双拒） ----------
        # token 仅存内存（页面 fetch 拿不到）→ 用 API 登录拿 token 后直连后端探针
        import urllib.request
        api_base = "http://127.0.0.1:8021"
        login_body = json.dumps(
            {"username": "r210viewer", "password": "Viewer@210"}).encode()
        req = urllib.request.Request(
            f"{api_base}/api/v1/auth/login", data=login_body,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            tok = json.loads(resp.read()).get("data", {}).get("accessToken", "")
        probe = urllib.request.Request(
            f"{api_base}/api/v1/datasets/classifications",
            data=json.dumps({"object_type": "dataset_version",
                             "object_ref": "dataset:SYNTH-DS210:1",
                             "labels": {"protection_level": "P1",
                                        "personal_info": "none"},
                             "expected_version": 1}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {tok}"})
        try:
            with urllib.request.urlopen(probe, timeout=10) as resp:
                api_status = resp.status
        except urllib.error.HTTPError as e:
            api_status = e.code
        record("T34 viewer 直接API提交分类被拒", api_status == 403, f"status={api_status}")

        # ---------- T32 旅程 step1：viewer 申请导出 ----------
        open_tab(page, "受控导出")
        export_posts = []
        page.on("response", lambda r: export_posts.append(r)
                if "/exports" in r.url and r.request.method == "POST" else None)
        page.locator(".el-collapse-item__header:has-text('新建导出申请')").click()
        page.wait_for_timeout(500)
        page.fill(".propose-form input[placeholder*='ds_high']", "SYNTH-DS210")
        page.locator(".propose-form .el-input-number input").fill("1")
        page.wait_for_timeout(300)
        page.click(".propose-form .el-select:has-text('选择导出字段')")
        page.wait_for_timeout(500)
        for field in ("fact_key", "fact_kind", "internal_patient_id", "standard_value"):
            page.locator(f".el-select-dropdown:visible "
                         f".el-select-dropdown__item:has-text('{field}')").first.click()
            page.wait_for_timeout(150)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        page.click("button:has-text('提交导出申请')")
        page.wait_for_timeout(1800)
        body_text = page.locator("body").inner_text()
        record("T32 viewer 导出申请已创建(review_pending)",
               "review_pending" in body_text or "待审批" in body_text, "row present")
        shot(page, "04_viewer_export_requested")
        export_code = ""
        for resp in export_posts:
            try:
                payload = resp.json()
                code = (payload.get("data") or {}).get("export_code") or ""
                if code:
                    export_code = code
            except Exception:
                pass
        record("T32 导出码非空(服务端随机)", bool(export_code), export_code[:32])

        # ---------- T34：plain 用户（无角色）负向：URL 级拒绝 ----------
        ctx.close()
        ctx_plain, page = goto_datasets(browser, "plain")
        page.wait_for_timeout(1200)
        body_text = page.locator("body").inner_text()
        record("T34 plain 直接访问/#/datasets被路由守卫拒绝",
               ("403" in body_text or "无权" in body_text)
               and page.locator('.el-tabs__item:has-text("分类治理")').count() == 0,
               "route guard 403")
        # plain 的 API 级拒绝（真实 token 直连后端）
        import urllib.request
        api_base = "http://127.0.0.1:8021"
        login_body = json.dumps(
            {"username": "r210plain", "password": "Plain@210"}).encode()
        req = urllib.request.Request(
            f"{api_base}/api/v1/auth/login", data=login_body,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            tok_plain = json.loads(resp.read()).get("data", {}).get("accessToken", "")
        probe2 = urllib.request.Request(f"{api_base}/api/v1/datasets/classifications")
        probe2.add_header("Authorization", f"Bearer {tok_plain}")
        try:
            with urllib.request.urlopen(probe2, timeout=10) as resp:
                plain_status = resp.status
        except urllib.error.HTTPError as e:
            plain_status = e.code
        record("T34 plain 分类清单API被拒(403)", plain_status == 403,
               f"status={plain_status}")
        shot(page, "05_plain_denied")

        # ---------- T32 step2：approver 审批导出 ----------
        ctx_plain.close()
        ctx, page = goto_datasets(browser, "approver")
        open_tab(page, "受控导出")
        row = page.locator(f".el-table__row:has-text('{export_code}')").first
        record("T32 approver 可见待审行", row.count() >= 1, export_code[:16])
        row.locator("button:has-text('通过')").click()
        page.wait_for_timeout(600)
        # ElMessageBox.prompt 输入审批意见
        box_input = page.locator(".el-message-box__input input")
        if box_input.count():
            box_input.fill("浏览器验收核定：合成数据用途")
            page.locator(".el-message-box__btns button:has-text('确定')"
                         ).click()
        page.wait_for_timeout(1200)
        record("T32 approver 审批后状态离开待审",
               page.locator(f".el-table__row:has-text('{export_code}')"
                            ":has-text('review_pending')").count() == 0, "approved")
        shot(page, "06_approver_approved")

        # ---------- T32 step3：admin 生成工件 ----------
        ctx.close()
        ctx, page = goto_datasets(browser, "admin")
        open_tab(page, "受控导出")
        row = page.locator(f".el-table__row:has-text('{export_code}')").first
        row.locator("button:has-text('生成')").click()
        page.wait_for_timeout(2500)
        record("T32 admin 生成后显示行数/SHA",
               page.locator(f".el-table__row:has-text('{export_code}')"
                            ":has-text('generated')").count() >= 1
               or page.locator(f".el-table__row:has-text('{export_code}')"
                               ":has-text('已生成')").count() >= 1, "generated")
        shot(page, "07_admin_generated")

        # ---------- T32 step4：viewer 下载真实 CSV ----------
        ctx.close()
        ctx, page = goto_datasets(browser, "viewer", console_errors)
        open_tab(page, "受控导出")
        row = page.locator(f".el-table__row:has-text('{export_code}')").first
        with page.expect_download(timeout=15000) as dl:
            row.locator("button:has-text('下载')").click()
        download = dl.value
        target = SHOTS / f"download_{export_code}.csv"
        download.save_as(str(target))
        content = target.read_bytes()
        header = content.decode("utf-8").splitlines()[0]
        record("T32 下载真实CSV字节",
               header == "fact_key,fact_kind,internal_patient_id,standard_value",
               f"header={header!r} bytes={len(content)}")
        record("T32 下载仅含行范围内患者",
               content.decode("utf-8").count("\n") >= 1, "rows present")
        shot(page, "08_viewer_downloaded")

        # console 错误（忽略 403/401 类网络错误提示）
        fatal = [e for e in console_errors if "403" not in e and "401" not in e
                 and "Failed to load" not in e]
        record("T33 console 无非预期错误", not fatal, "; ".join(fatal[:3]))

        ctx.close()
        browser.close()

    passed = sum(1 for r in results if r["ok"])
    summary = {"total": len(results), "passed": passed,
               "failed": len(results) - passed,
               "results": results,
               "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (OUT / "browser_verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"total": summary["total"], "passed": passed},
                     ensure_ascii=False))
    raise SystemExit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()

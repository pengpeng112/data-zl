# -*- coding: utf-8 -*-
"""FIX2 双视口实拍脚本（playwright headless，真 viewport 1600x900 + 1366x768）。

登录链：API login（refresh cookie 进 jar）+ multiple-tabs cookie + user-info localStorage
注入 -> 前端路由守卫放行，数据 API 首次 401 后自动 refresh 拿 access token。
密码经环境变量 FIX2_DEMO_PASSWORD 传入，不硬编码。
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8898"
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "screenshots"
OUT.mkdir(exist_ok=True)


def build_profile_js(data: dict) -> str:
    profile = {
        "avatar": data.get("avatar", ""),
        "username": data.get("username", "platform-admin"),
        "nickname": data.get("nickname", ""),
        "roles": data.get("roles", []),
        "permissions": data.get("permissions", []),
        "must_change_password": False,
        "user_identifier": data.get("user_identifier", ""),
        "accessToken": "",
        "expires": 0,
        "refreshToken": "",
    }
    return "try { localStorage.setItem('user-info', %s); } catch (e) {}" % json.dumps(
        json.dumps(profile, ensure_ascii=False)
    )


def login(context) -> str:
    resp = context.request.post(
        BASE + "/api/v1/auth/login",
        data={"username": "platform-admin", "password": os.environ["FIX2_DEMO_PASSWORD"]},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    body = resp.json()
    if not body.get("success"):
        raise SystemExit("login failed: " + json.dumps(body, ensure_ascii=False)[:300])
    context.add_cookies([{"name": "multiple-tabs", "value": "true", "url": BASE}])
    return build_profile_js(body["data"])


def pick_select(page, container_sel: str, keyword: str, option_text: str, close_after: bool = False,
               via_keyboard: bool = False):
    """Element Plus 2.11 el-select 交互（新版无 input[placeholder]）：
    点 .el-select__wrapper 展开 → 填内部 filterable 输入（触发 remote-method）
    → 选下拉选项。多选需要 close_after 手动收起。
    via_keyboard：两个 el-select 共享同一 options 数组时（寻径器 from/to），
    另一侧预建 popper 也含同名选项使点击目标歧义，改用 ArrowDown+Enter 键选。
    """
    page.click(f"{container_sel} .el-select__wrapper")
    page.fill(f"{container_sel} input.el-select__input", keyword)
    item = f'.el-select-dropdown:visible .el-select-dropdown__item:has-text("{option_text}")'
    page.wait_for_selector(item, timeout=10000)
    if via_keyboard:
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
    else:
        page.click(item)
    if close_after:
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)


def shot(page, name: str, results: dict):
    path = OUT / name
    page.screenshot(path=str(path))
    results[name] = str(path.relative_to(HERE.parent.parent.parent))
    print(f"[shot] {name}")


def run_viewport(p, width: int, height: int, plan: list, results: dict):
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        viewport={"width": width, "height": height}, locale="zh-CN"
    )
    profile_js = login(context)
    page = context.new_page()
    page.add_init_script(profile_js)
    tag = f"{width}x{height}"
    for fn, base_name in plan:
        full = f"{base_name}_{tag}.png"
        try:
            fn(page, full, results, tag)
        except Exception as exc:  # 单步失败不阻塞其余截图
            results[full] = f"FAILED: {type(exc).__name__}: {str(exc)[:200]}"
            print(f"[fail] {full}: {type(exc).__name__} {str(exc)[:200]}")
    browser.close()


# ---------- 各页拍摄函数（page 为已注入登录态的页面） ----------

def s_copilot_overview(page, full, results, tag):
    page.goto(BASE + "/#/asset/ai-sql?mode=copilot&system=DATA_CENTER", wait_until="domcontentloaded")
    page.wait_for_selector(".pf-title", timeout=20000)          # 精准双表关联寻径器
    page.wait_for_selector(".dialect-badge", timeout=15000)     # 方言徽标（异步加载）
    page.wait_for_timeout(600)
    shot(page, full, results)


def s_copilot_pitfalls(page, full, results, tag):
    if "copilot" not in page.url:
        page.goto(BASE + "/#/asset/ai-sql?mode=copilot&system=DATA_CENTER", wait_until="domcontentloaded")
        page.wait_for_selector(".pf-title", timeout=20000)
    page.fill('textarea[placeholder^="例如：离院方式"]', "病案首页和检查报告怎么关联")
    page.click('button:has-text("提问")')
    page.wait_for_selector('.el-tabs__item:has-text("本院避坑提示")', timeout=30000)
    page.click('.el-tabs__item:has-text("本院避坑提示")')
    page.wait_for_selector(".pitfall-item", timeout=15000)
    page.wait_for_timeout(400)
    shot(page, full, results)


def s_pathfinder_result(page, full, results, tag):
    if "copilot" not in page.url:
        page.goto(BASE + "/#/asset/ai-sql?mode=copilot&system=DATA_CENTER", wait_until="domcontentloaded")
        page.wait_for_selector(".pf-title", timeout=20000)
    pick_select(page, ".pf-row > .pf-select:nth-of-type(1)", "VISITS", "病案首页", via_keyboard=True)
    pick_select(page, ".pf-row > .pf-select:nth-of-type(2)", "EXAM_REPORT", "检查报告", via_keyboard=True)
    page.click('button:has-text("查找最短路径")')
    page.wait_for_selector('text=最短 2 跳', timeout=30000)
    page.wait_for_timeout(400)
    shot(page, full, results)


def s_sql_history_reuse(page, full, results, tag):
    page.goto(BASE + "/#/asset/ai-sql?mode=sql&system=DATA_CENTER", wait_until="domcontentloaded")
    page.wait_for_selector('button:has-text("回填重用")', timeout=20000)
    page.click('button:has-text("回填重用")')
    # textarea 值在 value 属性而非 text content，用 wait_for_function 断言
    page.wait_for_function(
        "() => Array.from(document.querySelectorAll('textarea'))"
        ".some(t => (t.value || '').includes('按离院方式统计病案首页人次'))",
        timeout=10000,
    )
    page.wait_for_timeout(400)
    shot(page, full, results)


def s_sql_preview_context(page, full, results, tag):
    page.goto(BASE + "/#/asset/ai-sql?mode=sql&system=DATA_CENTER", wait_until="domcontentloaded")
    page.wait_for_selector('button:has-text("预览上下文")', timeout=20000)
    page.fill('textarea[placeholder^="例如：按月统计"]', "按离院方式统计病案首页人次")
    pick_select(page, ".el-select.table-select", "VISITS", "病案首页", close_after=True)
    page.click('button:has-text("预览上下文")')
    page.wait_for_selector('text=Join 关系', timeout=30000)
    page.wait_for_timeout(500)
    shot(page, full, results)


def s_tables_page(page, full, results, tag):
    page.goto(BASE + "/#/asset/tables", wait_until="domcontentloaded")
    page.wait_for_selector('button:has-text("AI 问口径")', timeout=20000)
    page.wait_for_timeout(400)
    shot(page, full, results)


def s_graph_page(page, full, results, tag):
    page.goto(BASE + "/#/asset/graph", wait_until="domcontentloaded")
    page.wait_for_selector('button:has-text("AI 问口径")', timeout=30000)
    page.wait_for_timeout(600)
    shot(page, full, results)


def s_table_detail_drawer(page, full, results, tag):
    page.goto(BASE + "/#/asset/tables/R1/VISITS", wait_until="domcontentloaded")
    page.wait_for_selector('button:has-text("AI 寻径 / 问口径")', timeout=30000)
    page.click('button:has-text("AI 寻径 / 问口径")')
    page.wait_for_selector('text=问答焦点：R1.VISITS', timeout=30000)
    page.wait_for_timeout(600)
    shot(page, full, results)


def main() -> None:
    password = os.environ.get("FIX2_DEMO_PASSWORD")
    if not password:
        raise SystemExit("set FIX2_DEMO_PASSWORD first (isolated demo db credentials)")
    results: dict = {}
    plan_full = [
        (s_copilot_overview, "01_copilot_overview"),
        (s_copilot_pitfalls, "02_copilot_pitfalls_tab"),
        (s_pathfinder_result, "03_pathfinder_2hops"),
        (s_sql_history_reuse, "04_sql_history_reuse"),
        (s_sql_preview_context, "05_sql_preview_inspector"),
        (s_tables_page, "06_tables_page_ai_button"),
        (s_graph_page, "07_graph_page_ai_button"),
        (s_table_detail_drawer, "08_table_detail_drawer"),
    ]
    plan_core = [
        (s_copilot_overview, "09_copilot_overview"),
        (s_pathfinder_result, "10_pathfinder_2hops"),
        (s_sql_preview_context, "11_sql_preview_inspector"),
        (s_table_detail_drawer, "12_table_detail_drawer"),
    ]
    with sync_playwright() as p:
        run_viewport(p, 1600, 900, plan_full, results)
        run_viewport(p, 1366, 768, plan_core, results)
    print(json.dumps({"shots": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

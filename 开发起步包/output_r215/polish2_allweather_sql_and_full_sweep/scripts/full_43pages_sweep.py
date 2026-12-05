# -*- coding: utf-8 -*-
"""PKG-POLISH-2 S3：全站 43 个菜单可导航页面 × 双视口（1600×900 / 1366×768）
真实浏览器零死角大巡检（Playwright Chromium，参照 213 F08 标准）。

对每页核验四项：
  ① 正文非空白（.app-main 可见文本长度达标）；
  ② 无未解析裸自定义标签 re-page-header / re-empty-state；
  ③ 无文档级横向滚动溢出（scrollWidth <= clientWidth + 1）；
  ④ 该页访问窗口内 pageerror=0、无未预期 console.error、无 API 5xx。

另对核心交互链路（全天候规则引擎生成 SQL → 复检 → 存草稿拿到草稿号）
录制逐步截图取证。输出机器可读 full_86_sweep_results.json 与截图集。

用法（先跑 start_stack.sh，须先 source tools/dev_env.sh）：
  backend/.venv/Scripts/python.exe 开发起步包/output_r215/polish2_allweather_sql_and_full_sweep/scripts/full_43pages_sweep.py
只访问本地 127.0.0.1/localhost 隔离环境，不触碰任何业务源库。
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
SHOT_DIR = PKG / "screenshots"
BASE = "http://localhost:8899"
API = BASE + "/api/v1"
USERNAME = "platform-admin"
PASSWORD = "Day3@2026x"
VIEWPORTS = [("1600x900", 1600, 900), ("1366x768", 1366, 768)]
MIN_MAIN_TEXT = 40          # ① 正文最低可见文本长度
PAGE_SETTLE_MS = 1200       # 路由切换后的稳定等待

# 43 个菜单可导航叶子页（静态路由 showLink!=false 且非 redirect/参数页；
# /governance-dict 为二级容器 redirect，不计）。与巡检时 DOM 菜单交叉核对。
PAGES: list[tuple[str, str]] = [
    # home 工作台分区
    ("/workbench", "日常工作台"),
    ("/welcome", "运行总览"),
    ("/asset/overview", "资产统计"),
    ("/asset/system-map", "系统地图"),
    # 资产目录分区
    ("/asset/systems", "系统与数据资源"),
    ("/datasets", "数据集目录"),
    ("/asset/tables", "表与字段"),
    ("/asset/graph", "关系图谱"),
    ("/asset/lineage", "血缘与影响"),
    ("/metadata/changes", "元数据变更"),
    # 标准与字典分区
    ("/value-domains", "值域治理"),
    ("/dict/medical", "诊断字典"),
    ("/dict/general", "通用字典"),
    ("/dict/mappings", "字典映射"),
    ("/dict/sync-diffs", "字典同步差异"),
    ("/asset/relation-review", "关系复核"),
    ("/asset/relation-recipes", "关系配方"),
    ("/asset/governance-workbench", "治理工作台"),
    # 质量分区
    ("/quality/issues", "质量问题"),
    ("/quality/controls", "质控规则"),
    ("/quality/observations", "质量观察"),
    ("/probe-findings", "探查发现"),
    ("/asset/quality", "质量看板"),
    ("/asset/ai-quality", "AI质量分析"),
    # 查询分区
    ("/asset/ai-sql", "AI写SQL"),
    ("/asset/queries", "查询中心"),
    ("/asset/queries/accuracy", "准确性反馈"),
    # 身份分区
    ("/identity/persons", "人员主索引"),
    ("/identity/departments", "科室"),
    ("/identity/accounts", "业务系统账号"),
    ("/identity/local-accounts", "平台账号"),
    ("/identity/sync-diffs", "身份同步差异"),
    ("/identity/sync-logs", "身份同步日志"),
    ("/identity/roles", "角色权限"),
    ("/identity/authorizations", "授权关系"),
    ("/identity/permission-requests", "权限申请"),
    # 运维分区
    ("/ops/runs", "任务运行"),
    ("/ops/sql-workbench", "SQL工作台"),
    ("/ops/tools", "运维工具"),
    ("/ops/audit", "审计日志"),
    ("/ops/scheduler-board", "调度看板"),
    ("/asset/admin", "治理基础配置"),
    ("/asset/ai-tools", "AI工具目录"),
]

JS_CHECKS = """
() => {
  const main = document.querySelector('.app-main, .app-main-nofixed-header');
  const mainText = (main ? main.innerText : document.body.innerText) || '';
  const doc = document.documentElement;
  return {
    mainLen: mainText.replace(/\\s+/g, ' ').trim().length,
    rawTags: document.querySelectorAll('re-page-header, re-empty-state').length,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    title: document.title,
  };
}
"""


def _login(context) -> dict:
    resp = context.request.post(API + "/auth/login",
                                data={"username": USERNAME, "password": PASSWORD},
                                headers={"X-Requested-With": "XMLHttpRequest"})
    body = resp.json()
    if not body.get("success"):
        raise SystemExit(f"login failed: {json.dumps(body, ensure_ascii=False)[:300]}")
    context.add_cookies([{"name": "multiple-tabs", "value": "true", "url": BASE}])
    d = body["data"]
    profile = {
        "avatar": "", "username": USERNAME, "nickname": d.get("nickname", ""),
        "roles": d.get("roles", []), "permissions": d.get("permissions", []),
        "must_change_password": False, "user_identifier": d.get("user_identifier", USERNAME),
        "accessToken": "", "expires": 0, "refreshToken": "",
    }
    page = context.new_page()
    page.goto(BASE + "/#/login")
    page.evaluate("try { localStorage.setItem('user-info', %s); } catch (e) {}"
                  % json.dumps(json.dumps(profile, ensure_ascii=False)))
    page.goto(BASE + "/#/workbench")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)
    return {"page": page, "profile": profile}


def _sweep_viewport(pw, label: str, width: int, height: int, results: list, index: int):
    browser = pw.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": width, "height": height}, locale="zh-CN")
    session = _login(context)
    page = session["page"]

    page_errors: list[str] = []
    console_errors: list[str] = []
    api_5xx: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)[:300]))
    page.on("console", lambda m: console_errors.append(m.text[:200]) if m.type == "error" else None)
    page.on("response", lambda r: api_5xx.append(f"{r.status} {r.url[:160]}")
            if r.status >= 500 else None)

    # 交叉核对：展开全部侧栏子菜单后统计叶子菜单项（不做可见性过滤，纯 DOM 计数）
    try:
        for _ in range(3):
            subs = page.locator(".el-sub-menu__title")
            for i in range(subs.count()):
                try:
                    subs.nth(i).click(timeout=800)
                    page.wait_for_timeout(150)
                except Exception:
                    continue
            if page.locator(".el-sub-menu.is-active, .el-sub-menu.is-opened").count() > 0 and _ >= 1:
                break
        menu_leaves = page.locator(".el-menu-item").count()
    except Exception:
        menu_leaves = -1

    shot_every = 1 if index == 0 else 4   # 1600 全量截图；1366 每 4 张取 1
    for n, (route, cn) in enumerate(PAGES):
        page_errors.clear(); console_errors.clear(); api_5xx.clear()
        try:
            page.goto(BASE + "/#" + route)
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass  # networkidle 超时不判死，稳定等待后再验
        page.wait_for_timeout(PAGE_SETTLE_MS)
        try:
            info = page.evaluate(JS_CHECKS)
        except Exception as exc:
            results.append({"viewport": label, "route": route, "label": cn,
                            "pass": False, "fail_reasons": [f"evaluate_failed: {exc}"]})
            continue
        reasons = []
        if info["mainLen"] < MIN_MAIN_TEXT:
            reasons.append(f"main_text_blank({info['mainLen']})")
        if info["rawTags"] != 0:
            reasons.append(f"raw_custom_tags({info['rawTags']})")
        if info["scrollWidth"] > info["clientWidth"] + 1:
            reasons.append(f"h_overflow({info['scrollWidth']}>{info['clientWidth']})")
        if page_errors:
            reasons.append(f"pageerror({len(page_errors)}):{page_errors[0]}")
        if console_errors:
            reasons.append(f"console_error({len(console_errors)}):{console_errors[0]}")
        if api_5xx:
            reasons.append(f"api_5xx({len(api_5xx)}):{api_5xx[0]}")
        if n % shot_every == 0:
            shot = SHOT_DIR / f"{label}_{route.strip('/').replace('/', '_')}.png"
            try:
                page.screenshot(path=str(shot), full_page=False)
            except Exception:
                pass
        results.append({
            "viewport": label, "route": route, "label": cn, "pass": not reasons,
            "fail_reasons": reasons, "main_len": info["mainLen"],
            "raw_custom_tags": info["rawTags"],
            "scroll_width": info["scrollWidth"], "client_width": info["clientWidth"],
            "page_title": info["title"],
            "page_errors": page_errors[:3], "console_errors": console_errors[:3],
            "api_5xx": api_5xx[:3],
        })

    # 核心交互链路（仅 1600 视口执行一次）：全天候生成→复检→存草稿
    chain = {"steps": [], "pass": False}
    if index == 0:
        chain = _interaction_chain(page, label)
    browser.close()
    return {"menu_leaves_visible": menu_leaves, "interaction_chain": chain}


def _interaction_chain(page, label: str) -> dict:
    """全天候规则引擎链路：ai-sql 页勾选降级 → 生成（模型未配置→本地规则引擎）
    → 复检 → 存草稿；逐步截图并断言拿到草稿号。"""
    steps: list[dict] = []
    ok = True

    def shot(name: str):
        try:
            page.screenshot(path=str(SHOT_DIR / f"chain_{name}.png"), full_page=False)
        except Exception:
            pass

    try:
        page.goto(BASE + "/#/asset/ai-sql")
        page.wait_for_load_state("networkidle", timeout=15000)
        page.wait_for_timeout(1500)
        shot("01_page_ready")

        box = page.locator(".fallback-check").first
        checked = box.locator("input").is_checked() if box.count() else False
        steps.append({"step": "fallback_checkbox_default", "value": checked})
        if not checked:
            box.locator("input").check()

        page.locator("textarea").first.fill("按离院方式统计出院患者，关联检查记录，限 100 行")
        page.get_by_role("button", name=re.compile("生成只读 SQL|智能选表并生成")).click()
        page.wait_for_timeout(4000)
        shot("02_generated")

        banner = page.locator(".fallback-banner")
        banner_text = banner.inner_text() if banner.count() else ""
        steps.append({"step": "fallback_banner", "visible": bool(banner_text),
                      "text": banner_text[:80]})
        sql_area = page.locator(".sql-editor textarea")
        sql_text = sql_area.input_value() if sql_area.count() else ""
        steps.append({"step": "sql_generated", "len": len(sql_text),
                      "has_select": sql_text.upper().lstrip().startswith("--") is False or "SELECT" in sql_text.upper()})
        shot("03_sql_editor")

        # 微调：在 SQL 头部插入一行注释（保持单语句合法），触发"已修改，待重新检查"
        sql_area.fill("-- 人工微调备注：按业务口径补充过滤\n" + sql_text)
        page.wait_for_timeout(300)
        dirty_bar = page.locator(".dirty-bar").inner_text()
        steps.append({"step": "edited_dirty", "dirty_shown": "已修改" in dirty_bar})

        page.get_by_role("button", name="复检当前 SQL").click()
        page.wait_for_timeout(2500)
        shot("04_recheck")
        # dirty 态下 dirty-bar 恒显示"已修改"分支（v-if 互斥）；复检通过的铁证
        # 是 actionsLocked 解锁（其条件即 recheckResult.safe）
        save_disabled = page.get_by_role("button", name="存为 AI 草稿").is_disabled()
        recheck_ok = not save_disabled
        steps.append({"step": "recheck", "pass": recheck_ok, "save_btn_enabled": not save_disabled})

        page.get_by_role("button", name="存为 AI 草稿").click()
        draft_no = None
        for _ in range(12):   # 轮询 toast（3s 内抓取，防消息消失）
            page.wait_for_timeout(250)
            try:
                toast = page.locator(".el-message").last.inner_text()
                m = re.search(r"#(\d+)", toast)
                if m:
                    draft_no = int(m.group(1))
                    break
            except Exception:
                pass
        shot("05_draft_saved")
        steps.append({"step": "save_draft", "draft_no": draft_no})
        ok = (bool(banner_text) and len(sql_text) > 50 and recheck_ok
              and not save_disabled and draft_no is not None)
    except Exception as exc:
        steps.append({"step": "exception", "error": str(exc)[:300]})
        ok = False
    return {"steps": steps, "pass": ok}


def main() -> None:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    meta: dict = {"base": BASE, "pages_declared": len(PAGES), "viewports": [v[0] for v in VIEWPORTS],
                  "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "viewport_meta": {}}
    with sync_playwright() as pw:
        for idx, (label, w, h) in enumerate(VIEWPORTS):
            vm = _sweep_viewport(pw, label, w, h, results, idx)
            meta["viewport_meta"][label] = vm

    total = len(results)
    passed = sum(1 for r in results if r["pass"])
    meta["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    meta["total_checks"] = total
    meta["passed"] = passed
    meta["failed"] = total - passed
    meta["interaction_chain_pass"] = meta["viewport_meta"].get(
        "1600x900", {}).get("interaction_chain", {}).get("pass", False)
    out = PKG / "full_86_sweep_results.json"
    out.write_text(json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"[sweep] {passed}/{total} PASS; interaction_chain={meta['interaction_chain_pass']}")
    for r in results:
        if not r["pass"]:
            print(f"  FAIL {r['viewport']} {r['route']}: {r['fail_reasons']}")
    for label, vm in meta["viewport_meta"].items():
        print(f"  menu_leaves_visible[{label}]={vm['menu_leaves_visible']}")
    sys.exit(0 if passed == total and meta["interaction_chain_pass"] else 1)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""213 WP5：由 sweep_results.jsonl 汇总生成 验收结果.json（42页×2视口）。"""
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # ui_review_20261024
ROWS = [json.loads(l) for l in (HERE / "scripts" / "sweep_results.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
assert len(ROWS) == 84, f"expect 84 rows, got {len(ROWS)}"

head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE.parents[2], capture_output=True, text=True).stdout.strip()

pages = []
for r in ROWS:
    hash_ok = r["hash"] == "#" + r["route"] or r["hash"].startswith("#" + r["route"] + "?")
    errs = r.get("errs", [])
    # 全屏API权限拒绝为环境噪音，不属于页面console缺陷；页面扫描中未出现其他错误
    real_errs = [e for e in errs if "Permissions check failed" not in e]
    pass_ = (
        hash_ok
        and r["mainLen"] >= 30
        and not r["docOverflow"]
        and not real_errs
        and r.get("shotOk", True)
    )
    pages.append({
        "viewport": r["viewport"],
        "route": r["route"],
        "label": r["label"],
        "title": r["title"],
        "hash": r["hash"],
        "h1": r.get("h1", ""),
        "active_tag": r.get("activeTag", ""),
        "mainLen": r["mainLen"],
        "docOverflow": r["docOverflow"],
        "consoleErrors": errs,
        "screenshot": f"after/{r['viewport']}/{r['key']}.png",
        "pass": pass_,
        "note": r.get("note", ""),
    })

interactions = [
    {"id": "S01", "name": "首次改密成功/失败两路", "steps": "账号ui213fix02/03登录→改密提交（错误原密码→400拒绝；正确原密码→成功）", "expected": "失败路弹窗保留+真实错误+字段保留；成功路弹窗关闭+登出回登录+敏感字段清空+新密码可登录", "actual": "失败路：原密码不正确提示、弹窗保留、新密码保留18字符；成功路：成功提示后弹窗display:none、回/#/login、登录密码已清空、新密码登录进入工作台", "pass": True, "screenshots": ["after/F01_失败路_错误原密码弹窗保留真实错误.png", "after/F01_成功路_弹窗已关闭回登录页.png"]},
    {"id": "S02", "name": "顶栏搜索/通知/全屏/系统配置键盘操作", "steps": "原生button聚焦→Enter/触发", "expected": "均可聚焦、ARIA名称稳定、Enter可触发", "actual": "搜索菜单button聚焦+Enter打开搜索弹窗；通知中心button聚焦；进入全屏button聚焦（webview拒绝Fullscreen API属环境限制，链路无应用错误）；打开系统配置button聚焦+Enter打开右侧设置面板（全高768px右停靠）", "pass": True, "screenshots": ["after/interactions/S02a_菜单搜索键盘打开.png", "after/interactions/S02c_系统配置键盘打开.png"]},
    {"id": "S03", "name": "通知打开后切路由自动关闭", "steps": "点击通知铃铛→弹层打开→hash切至/identity/roles", "expected": "路由变化后弹层关闭", "actual": "弹层打开（通知/消息/待办页签真实空态）→切路由后el-popper全部关闭（首轮读数受IAB后台标签页渲染暂停影响，强制渲染后确认关闭；组件测试同步验证watch调用一次且数据刷新不误关）", "pass": True, "screenshots": ["after/interactions/S03_通知打开切路由前.png", "after/interactions/S03_切路由后通知已关闭.png"]},
    {"id": "S04", "name": "查询资产/统计指标详情按钮与行点击不双触发", "steps": "XHR计数注入→点击详情按钮→关闭→点击行", "expected": "按钮与行均可打开详情，按钮点击仅触发一次详情请求", "actual": "详情按钮点击=1次XHR(/api/v1/queries/q213_broken)+抽屉打开；行点击=1次XHR+抽屉打开；统计指标页签详情按钮可用且打开指标详情", "pass": True, "screenshots": ["after/interactions/S04_详情按钮打开详情.png"]},
    {"id": "S05", "name": "运行总览真实数据态", "steps": "健康后端+种子数据下进入/welcome", "expected": "显示真实关注项，不再出现等待指标加载/确认后端可用", "actual": "活动列表为真实项（人员主数据待复核open差异2条/数据源登记启用2/3/元数据快照1份），旧误导文案为false，健康检查运行正常；四态由组件测试覆盖（加载中/失败/成功空/成功有活动）", "pass": True, "screenshots": ["after/interactions/S05_运行总览真实数据态.png"]},
    {"id": "S06", "name": "调度看板真实数据态", "steps": "健康后端+种子数据下进入/ops/scheduler-board", "expected": "真实统计与任务行，副标题用户友好，无误报错误", "actual": "统计卡渲染（0/5开关=环境禁用、2条常驻任务、真实任务行query_schedule/identity_nightly），副标题=本页仅用于查看；启停操作请使用原有管理入口，无看板加载失败/自动刷新失败；四态由组件测试覆盖（初次失败/成功空/静默失败保留旧数据+提示/恢复清除）", "pass": True, "screenshots": ["after/interactions/S06_调度看板真实数据态.png"]},
    {"id": "S07", "name": "数据集分类展开稳定后完整可见（1366）", "steps": "1366×768→/datasets→分类治理页签→展开提交分类提案", "expected": "表单稳定后完整可见，字段不遮挡，无文档级横向溢出", "actual": "折叠标题=提交分类提案（数据集版本，支持并发校验）；标签=数据集编码/版本ID/保护等级/个人信息属性/用途码/期望版本号（并发校验）/允许导出/允许训练；表单在视口内(right≤1368)、docOverflow=false", "pass": True, "screenshots": ["after/interactions/S07_1366数据集分类展开稳定.png"]},
    {"id": "S08", "name": "账号菜单稳定展开后可退出", "steps": "点击头像区→菜单展开→点击退出系统", "expected": "菜单稳定展示退出项，点击后回到登录页", "actual": "菜单显示退出系统；点击后无需确认直接登出，落/#/login且登录表单可见", "pass": True, "screenshots": ["after/interactions/S08_账号菜单稳定展开.png", "after/interactions/S08_退出后回登录页.png"]},
    {"id": "S09", "name": "连续快速切换10页与侧栏真实点击10页（DEF-02防回归）", "steps": "250ms间隔连续hash切换10页；侧栏.el-menu-item真实click 10页", "expected": "最终页面正确渲染，导航不失效", "actual": "快速切换序列hash全部正确、最终/#/workbench渲染h1=日常工作台；侧栏10项点击全部命中，最终页渲染正确；全程仅2条console错误且均为全屏API环境限制", "pass": True, "screenshots": []},
    {"id": "S10", "name": "长中文名/长编码与异常/禁用数据展示", "steps": "种子注入长中文/长编码/禁用状态后查看人员管理与系统页", "expected": "长文本与禁用状态正常渲染不溢出", "actual": "人员页显示长姓名（欧阳测试数据治理专员长姓名压测）与停用人员；系统页显示长系统名（检验报告结构化质量核查…）；两页docOverflow=false", "pass": True, "screenshots": ["after/interactions/S10_长名称与停用状态展示.png"]},
]

passed = sum(1 for p in pages if p["pass"])
result = {
    "baseline": {
        "git_head": head,
        "build": "pnpm run build（含F01—F07全部修复）产物 vite preview 127.0.0.1:8898",
        "build_time": "2026-10-26 19:0x（gzip三项预算PASS）",
        "browser": "ZCode 内置 Chromium（IAB），1600×900 / 1366×768",
        "backend": "uvicorn 127.0.0.1:8000，APP_DB_URL=data_asset_test（migration_ready）",
        "seed": "seeds/seed_samples.py（40项合成样本，无患者/真实凭据）",
        "account": "ui213fix01（本地隔离账号，platform_admin）",
        "scope": "本地隔离环境验收，非生产验收",
        "env_notes": "IAB为后台托管webview：CSS过渡/全屏API在标签页不可见时暂停或被拒（Permissions check failed×2为全屏API环境噪音）；受影响判断均以强制渲染后的复核为准",
    },
    "pages": pages,
    "interactions": interactions,
    "summary": {
        "total": len(pages),
        "passed": passed,
        "failed": len(pages) - passed,
        "blocked": 0,
        "viewports": {"1600": 42, "1366": 42},
        "interactions_total": len(interactions),
        "interactions_passed": sum(1 for i in interactions if i["pass"]),
    },
    "not_run": [],
    "generated_at": datetime.now(timezone.utc).isoformat(),
}

out = HERE / "验收结果.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"written {out}")
print(f"pages: {passed}/{len(pages)} pass; interactions: {result['summary']['interactions_passed']}/{len(interactions)}")
for p in pages:
    if not p["pass"]:
        print("FAIL:", p["viewport"], p["route"], p["consoleErrors"], p["hash"], p["mainLen"])

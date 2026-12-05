#!/usr/bin/env python3
"""ai_navigator.py —— 面向后续 AI 的极简目录与代码导航生成器（PKG-DAY1 T2）。

定位：给"笨 AI"用的本地缓存视图，避免全仓乱扫；**不是权威入口**——
路由/权限/文档状态以 frontend/src/router、backend/app/api/v1、README/55 当前内容为准。

产出（tools/.cache/ai_nav/，已被 .gitignore 的 /tools/.cache/ 覆盖）：
  00_CODE_ROUTE_MAP.md           前端分区→路由→标题→视图→权限码→API模块；
                                 后端 API 模块→前缀→文件→核心 Service；
                                 13 个他人域保护文件黑名单 + 常用验收命令（≤250 行）
  01_HOSPITAL_PITFALLS_DIGEST.json  AGENTS.md「探库/写 SQL 硬约束」9 条结构化摘要 +
                                 高频万能主键 + 值域要点 + 固定机构字段 + 新HIS FXHIS 事实
  02_DOC_FAMILY_INDEX.json       基于 build_repo_manifest 输出的三类精简文档索引：
                                 权威入口 / 最新模块计划(204~221) / 机器可读资产包
  index.json                     上述内容的机器可读聚合，供 --query 秒级检索

用法：
  python tools/ai_navigator.py --build
  python tools/ai_navigator.py --query <关键词>        # 如 ai-sql / value_domains / 人员 / 分类分级
  python tools/ai_navigator.py --query <关键词> --json
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT_DIR = REPO / "tools" / ".cache" / "ai_nav"
GITIGNORE_CACHE_LINE = "/tools/.cache/"

# ---------------------------------------------------------------- 基础扫描工具

COMPONENT_RE = re.compile(r'component:\s*(?:\(\)\s*=>\s*)?import\(\s*"([^"]+)"\s*\)')
QUOTED_ITEM_RE = re.compile(r'"([^"]*)"|\'([^\']*)\'')
API_ROUTER_RE = re.compile(r"router\s*=\s*APIRouter\(")
SERVICE_IMPORT_RE = re.compile(
    r"from\s+(?:\.{3}|app\.)services(?:\.([A-Za-z_]\w*))?\s+import\s+([^\n(#]*)")
VIEW_API_IMPORT_RE = re.compile(r'["\']@/api/([A-Za-z0-9_-]+)["\']')
TABLENAME_RE = re.compile(r'__tablename__\s*=\s*"([^"]+)"')
CLASS_RE = re.compile(r"^class\s+([A-Za-z_]\w*)", re.MULTILINE)


def _skip_string_backward(text: str, i: int) -> int:
    """i 指向字符串收尾引号，返回跳过整个字符串后的起点（处理 \\" 转义）。"""
    quote = text[i]
    j = i - 1
    backslashes = 0
    while j >= 0 and text[j] == "\\":
        backslashes += 1
        j -= 1
    if backslashes % 2 == 1:
        return i - 1  # 转义引号，只回退一格
    j = i - 1
    while j >= 0:
        if text[j] == quote:
            k = j - 1
            b = 0
            while k >= 0 and text[k] == "\\":
                b += 1
                k -= 1
            if b % 2 == 0:
                return j - 1
        j -= 1
    return -1


def find_enclosing_object(text: str, idx: int) -> tuple[int, int] | None:
    """从 idx 向前找包含它的最近 {...} 对象，返回 (start, end)；失败返回 None。"""
    i = idx - 1
    depth = 0
    while i >= 0:
        ch = text[i]
        if ch in "\"'`":
            i = _skip_string_backward(text, i)
            if i < 0:
                return None
            continue
        if ch == "}":
            depth += 1
        elif ch == "{":
            if depth == 0:
                start = i
                # 前向匹配右括号
                d = 0
                j = start
                in_str = False
                quote = ""
                while j < len(text):
                    c = text[j]
                    if in_str:
                        if c == "\\":
                            j += 2
                            continue
                        if c == quote:
                            in_str = False
                    elif c in "\"'`":
                        in_str = True
                        quote = c
                    elif c == "{":
                        d += 1
                    elif c == "}":
                        d -= 1
                        if d == 0:
                            return (start, j)
                    j += 1
                return None
            depth -= 1
        i -= 1
    return None


def extract_string_prop(object_text: str, prop: str) -> str:
    m = re.search(rf'\b{re.escape(prop)}:\s*"([^"]*)"', object_text)
    return m.group(1) if m else ""


def extract_array_prop(object_text: str, prop: str) -> list[str]:
    m = re.search(rf"\b{re.escape(prop)}:\s*\[([^\]]*)\]", object_text)
    if not m:
        return []
    return [a or b for a, b in QUOTED_ITEM_RE.findall(m.group(1))]


def extract_bool_prop(object_text: str, prop: str, default: bool = True) -> bool:
    m = re.search(rf"\b{re.escape(prop)}:\s*(true|false)\b", object_text)
    return (m.group(1) == "true") if m else default


# ---------------------------------------------------------------- 前端路由解析

def parse_router_module(text: str, module_file: str = "") -> dict:
    """解析 router/modules/*.ts：返回 {partition, partition_path, routes:[...]}。

    兼容 `export default {…children:[…]}`（对象式）与 `export default [ … ]`（数组式）。
    只采集带 `component: () => import("…")` 的叶子路由对象。
    """
    partition = ""
    partition_path = ""
    m = re.search(r"export\s+default\s*\{", text)
    if m:
        span = find_enclosing_object(text, m.end())
        if span:
            head = text[span[0]: span[1] + 1]
            partition = extract_string_prop(_meta_block(head), "title")
            partition_path = extract_string_prop(head, "path")
    if not partition:
        partition = f"（全屏/兼容路由 {module_file or ''}）".strip()

    routes = []
    for cm in COMPONENT_RE.finditer(text):
        span = find_enclosing_object(text, cm.start())
        if not span:
            continue
        obj = text[span[0]: span[1] + 1]
        meta = _meta_block(obj)
        routes.append({
            "partition": partition,
            "partition_path": partition_path,
            "path": extract_string_prop(obj, "path"),
            "name": extract_string_prop(obj, "name"),
            "view": cm.group(1),
            "title": extract_string_prop(meta, "title"),
            "auths": extract_array_prop(meta, "auths"),
            "roles": extract_array_prop(meta, "roles"),
            "show_link": extract_bool_prop(meta, "showLink", default=True),
        })
    return {"partition": partition, "partition_path": partition_path, "routes": routes}


def _meta_block(object_text: str) -> str:
    """提取对象内 meta: {...} 子块；无则返回原文（顶层兜底）。"""
    m = re.search(r"\bmeta:\s*\{", object_text)
    if not m:
        return object_text
    span = find_enclosing_object(object_text, m.end())
    return object_text[span[0]: span[1] + 1] if span else object_text


def view_api_modules(view_source: str) -> list[str]:
    """从 .vue/.ts 源码提取调用的 @/api/<模块> 名（去重保序）。"""
    seen: list[str] = []
    for m in VIEW_API_IMPORT_RE.finditer(view_source):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


# ---------------------------------------------------------------- 后端 API 解析

def parse_api_module(text: str, module_file: str = "") -> dict:
    """解析 api/v1/*.py：返回 {module, prefix, tags, file, services}。"""
    prefix = ""
    tags: list[str] = []
    m = API_ROUTER_RE.search(text)
    if m:
        call = _call_text(text, m.end() - 1)  # m.end()-1 位于 '(' 附近
        if call:
            pm = re.search(r'prefix\s*=\s*"([^"]+)"', call)
            prefix = pm.group(1) if pm else ""
            tm = re.search(r"tags\s*=\s*\[([^\]]*)\]", call)
            if tm:
                tags = [a or b for a, b in QUOTED_ITEM_RE.findall(tm.group(1))]
    services: list[str] = []
    for m2 in SERVICE_IMPORT_RE.finditer(text):
        module, imported = m2.group(1), (m2.group(2) or "").strip()
        names = [module] if module else [
            n.strip().split(" as ")[0].strip()
            for n in imported.split(",") if n.strip()
        ]
        for name in names:
            if name and name[0].islower() and name not in services:
                services.append(name)
    return {"module": Path(module_file).stem, "prefix": prefix, "tags": tags,
            "file": module_file, "services": services}


def _call_text(text: str, open_paren_hint: int) -> str:
    """从 router = APIRouter( 的 '(' 起截取到配对 ')' 的调用文本。"""
    i = text.find("(", open_paren_hint)
    if i < 0:
        return ""
    depth = 0
    j = i
    in_str = False
    quote = ""
    while j < len(text):
        c = text[j]
        if in_str:
            if c == "\\":
                j += 2
                continue
            if c == quote:
                in_str = False
        elif c in "\"'":
            in_str = True
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
        j += 1
    return ""


def scan_model_file(text: str, module_file: str = "") -> dict:
    return {
        "module": Path(module_file).stem,
        "file": module_file,
        "tables": TABLENAME_RE.findall(text),
        "classes": CLASS_RE.findall(text),
    }


# ---------------------------------------------------------------- AGENTS.md 陷阱摘要

PITFALL_SECTION_RE = re.compile(r"##\s*探库/写\s*SQL\s*时的硬约束[^\n]*\n(.*?)(?=\n##\s)", re.DOTALL)
PITFALL_ITEM_RE = re.compile(r"^\d+\.\s", re.MULTILINE)
ORG_FIELD_RE = re.compile(r"'(\d{8}[A-Z]?|[0-9]{6})'\s*AS\s+(ORG_CODE|ORG_NAME|DISTRICT_CODE|ID)\b[^'\n]*('49557032X'\|\|'[^']*')?")
FXHIS_LINE_RE = re.compile(r"^.*FXHIS.*$", re.MULTILINE)


def extract_pitfalls(agents_text: str) -> list[dict]:
    """提取 AGENTS.md 硬约束编号条目：{no,title,detail}。"""
    section = PITFALL_SECTION_RE.search(agents_text)
    if not section:
        return []
    body = section.group(1)
    marks = list(PITFALL_ITEM_RE.finditer(body))
    items: list[dict] = []
    for i, mm in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        raw = body[mm.start():end].strip()
        lines = raw.splitlines()
        first = lines[0]
        no = int(re.match(r"(\d+)\.", first).group(1))
        bold = re.search(r"\*\*(.+?)\*\*", first)
        if bold:
            title = bold.group(1)
        else:
            title = re.sub(r"^\d+\.\s*", "", first).split("：")[0].split("。")[0]
        detail = re.sub(r"\s+", " ", " ".join(lines)).strip()
        items.append({"no": no, "title": title, "detail": detail})
    return items


def extract_value_domain_essentials(agents_text: str) -> list[dict]:
    """硬约束#6 下的值域子条目（离院方式/急诊标志/病理 schema 等）。"""
    section = PITFALL_SECTION_RE.search(agents_text)
    if not section:
        return []
    body = section.group(1)
    marks = list(PITFALL_ITEM_RE.finditer(body))
    essentials = []
    for i, mm in enumerate(marks):
        if not mm.group(0).startswith("6."):
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        for line in body[mm.start():end].splitlines():
            stripped = line.strip()
            if not stripped.startswith("- ") or stripped.startswith("- **"):
                continue
            topic = re.split(r"[`：:]", stripped[2:], maxsplit=1)[0].strip()
            essentials.append({"topic": topic, "fact": re.sub(r"\*\*", "", stripped[2:])})
    return essentials


def extract_fixed_org_fields(agents_text: str) -> dict:
    """值域映射模式小节中的固定机构字段。"""
    fields: dict[str, str] = {}
    m = re.search(r"固定机构字段：([^。]+)。", agents_text)
    if m:
        for pair in re.findall(r"'([^']+)'\s+AS\s+(\w+)", m.group(1)):
            fields[pair[1]] = pair[0]
    idm = re.search(r"ID\s*=\s*`([^`]+)`", agents_text)
    if idm:
        fields["ID"] = idm.group(1)
    return fields


def extract_fxhis_facts(identity_state_doc: str, report_219_lines: list[str] | None = None) -> dict:
    """新 HIS 产品 schema=FXHIS 的关键事实（来自 identity_account_state.py 文档串与 219 报告）。"""
    facts = [re.sub(r"``", "", line.strip(" -")) for line in FXHIS_LINE_RE.findall(identity_state_doc or "")][:6]
    for line in report_219_lines or []:
        line = line.strip()
        if "FXHIS" in line and line not in facts:
            facts.append(line)
        if len(facts) >= 8:
            break
    return {"product_schema": "FXHIS", "facts": facts,
            "source": "backend/app/services/identity_account_state.py 模块文档串 + 219 报告"}


UNIVERSAL_KEYS = {
    "住院": "PATIENT_ID + VISIT_ID",
    "门诊": "OUTPATIENT_NUM",
    "检验": "TEST_NO",
    "检查": "EXAM_NO",
    "source": "AGENTS.md 硬约束#8（HIS 万能主键）",
}

VALUE_DOMAIN_LOOKUP_ORDER = [
    "平台 GET /api/v1/ai/system-context（响应 value_domains 段=该系统全部 confirmed 值域+陷阱）",
    "开发起步包/数据资产_资产包/value_domains.json（超 max_age_days=7 须提示重导）",
    "开发起步包/148_病案首页关键值域与离院方式口径字典.md（平台导出视图，勿手改）",
    "三处均无 → SQL 注释【值域待确认：…】禁止假设",
]


# ---------------------------------------------------------------- 文档家族索引

AUTHORITY_PATHS = ["INDEX.md", "AGENTS.md", "CLAUDE.md"]
AUTHORITY_PATTERNS = [re.compile(r"^开发起步包/README\.md$"), re.compile(r"^开发起步包/55_系统未完成事项统一执行计划\.md$")]
MODULE_PLAN_RE = re.compile(r"^开发起步包/(\d{3})_")


def build_doc_families(manifest: dict) -> dict:
    """从 repo_manifest 输出构建三类精简索引（不含 _archive 明细）。"""
    items = manifest.get("items", {})
    authority, plans, packages = [], [], []

    def purpose_of(item: dict) -> str:
        hint = item.get("status_hint") or ""
        if hint and hint != "未标注":
            return f"{hint}"
        return item.get("artifact_class") or ""

    for path in AUTHORITY_PATHS:
        item = items.get(path)
        if item:
            authority.append({"path": path, "purpose": "启动路由/规则", "mtime": item.get("mtime")})
    for path, item in items.items():
        if any(p.match(path) for p in AUTHORITY_PATTERNS):
            authority.append({"path": path, "purpose": "唯一目录 / 唯一未完成入口", "mtime": item.get("mtime")})
        m = MODULE_PLAN_RE.match(path)
        if m and "_archive" not in path:
            num = int(m.group(1))
            if 204 <= num <= 221:
                plans.append({"path": path, "num": num, "purpose": purpose_of(item),
                              "status_hint": item.get("status_hint") or "", "mtime": item.get("mtime")})
        if path.startswith("开发起步包/数据资产_") and "_archive" not in path:
            packages.append({"path": path, "purpose": "机器可读资产包（平台不可用时回退，先看 catalog/manifest）",
                             "mtime": item.get("mtime")})
    plans.sort(key=lambda x: x["num"])
    authority.sort(key=lambda x: x["path"])
    packages.sort(key=lambda x: x["path"])
    return {
        "families": {
            "authority_entries": authority,
            "module_plans_204_221": plans,
            "machine_asset_packages": packages,
        },
        "manifest_generated_at": manifest.get("generated_at"),
        "note": "不含 _archive 明细；状态以 55/README 当前内容为准，本索引只是缓存视图",
    }


# ---------------------------------------------------------------- 构建/查询 主流程

def protected_files(repo: Path = REPO) -> list[str]:
    """13 个他人域保护文件：优先解析 tools/dev_env.sh OTHER_DOMAIN_FILES（单一来源）。"""
    dev_env = repo / "tools" / "dev_env.sh"
    if dev_env.exists():
        text = dev_env.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"OTHER_DOMAIN_FILES=\((.*?)\)", text, re.DOTALL)
        if m:
            found = [a or b for a, b in QUOTED_ITEM_RE.findall(m.group(1))]
            if found:
                return found
    return [
        "frontend/src/layout/index.vue",
        "frontend/src/layout/components/lay-content/index.vue",
        "frontend/src/layout/components/lay-setting/index.vue",
        "frontend/src/layout/hooks/useDataThemeChange.ts",
        "frontend/src/layout/hooks/useTag.ts",
        "frontend/src/store/modules/app.ts",
        "frontend/src/layout/captureMode.ts",
        "frontend/tests/competitionCaptureMode.test.ts",
        "tools/capture_ai_patrol_gif.py",
        "tools/capture_competition_ai_demos.py",
        "tools/capture_competition_screens.py",
        "tools/capture_four_governance_screens.py",
        "tools/capture_governance_gifs.py",
    ]


TEST_COMMANDS = [
    ("前端门禁", "cd frontend && pnpm run typecheck && pnpm exec vitest run && pnpm run build（必须 pnpm）"),
    ("后端测试", "cd backend && .venv/Scripts/python.exe -m pytest tests/ -q（隔离库须先 source tools/dev_env.sh 推导 APP_TEST_DB_URL）"),
    ("纯逻辑子集", ".venv/Scripts/python.exe -m pytest tests/db_guard tests/alembic_env -q（无库门禁）"),
    ("迁移链", "python tools/check_migrations_tracked.py"),
    ("目录自检", "python tools/check_doc_index.py --check --json"),
    ("文档导航重建", "python tools/ai_navigator.py --build"),
]


def scan_frontend(repo: Path) -> list[dict]:
    routes = []
    for f in sorted((repo / "frontend/src/router/modules").glob("*.ts")):
        parsed = parse_router_module(f.read_text(encoding="utf-8", errors="replace"), f.name)
        for r in parsed["routes"]:
            view_rel = r["view"].replace("@/", "frontend/src/")
            view_file = repo / view_rel
            api_mods = view_api_modules(view_file.read_text(encoding="utf-8", errors="replace")) if view_file.exists() else []
            r["view_rel"] = view_rel
            r["api_modules"] = api_mods
            routes.append(r)
    routes.sort(key=lambda r: (r["partition"], r["path"]))
    return routes


def scan_backend(repo: Path) -> list[dict]:
    apis = []
    base = repo / "backend/app/api/v1"
    for f in sorted(base.glob("*.py")):
        if f.name == "__init__.py":
            continue
        apis.append(parse_api_module(f.read_text(encoding="utf-8", errors="replace"),
                                     f.relative_to(repo).as_posix()))
    return apis


def scan_models(repo: Path) -> list[dict]:
    models = []
    for f in sorted((repo / "backend/app/models").glob("*.py")):
        if f.name == "__init__.py":
            continue
        models.append(scan_model_file(f.read_text(encoding="utf-8", errors="replace"),
                                      f.relative_to(repo).as_posix()))
    return models


def render_code_route_map(routes: list[dict], apis: list[dict], protected: list[str],
                          generated_at: str) -> str:
    lines = [
        "# 代码路由地图（AI 导航缓存，非权威）",
        f"> 由 tools/ai_navigator.py --build 生成于 {generated_at}；路由/权限以 frontend/src/router 与 backend/app/api/v1 当前代码为准。",
        "",
        "## 一、前端页面导航（分区 → 路由 → 标题 → 视图 → 权限码 → API 模块）",
        "",
        "| 分区 | 路由 path | 页面标题 | 视图文件 | auths | API 模块 |",
        "|---|---|---|---|---|---|",
    ]
    for r in routes:
        auths = "、".join(r["auths"]) or ("-（roles: " + "、".join(r["roles"]) + "）" if r["roles"] else "-")
        title = r["title"] or r["name"]
        flag = "（隐藏）" if not r["show_link"] else ""
        lines.append(f"| {r['partition']} | `{r['path']}` | {title}{flag} | {r['view_rel']} | {auths} | {'、'.join(r['api_modules']) or '-'} |")
    lines += [
        "",
        "## 二、后端 API 模块导航（模块 → 路由前缀 → 文件 → 核心 Service）",
        "",
        "| API 模块 | 路由前缀 | 文件 | 核心 Service |",
        "|---|---|---|---|",
    ]
    for a in apis:
        svcs = a["services"]
        shown = "、".join(svcs[:3]) + (f" 等{len(svcs)}个" if len(svcs) > 3 else "")
        lines.append(f"| {a['module']} | `{a['prefix'] or '-'}` | {a['file']} | {shown or '-'} |")
    lines += [
        "",
        "## 三、他人域保护文件黑名单（13 个，任何任务禁止修改；来源 tools/dev_env.sh）",
        "",
    ]
    lines += [f"- {p}" for p in protected]
    lines += [
        "",
        "## 四、常用验收命令",
        "",
    ]
    lines += [f"- **{name}**：`{cmd}`" for name, cmd in TEST_COMMANDS]
    lines.append("")
    return "\n".join(lines)


def load_manifest(repo: Path) -> dict:
    path = repo / "tools/.cache/repo_manifest.json"
    if not path.exists():
        return {"items": {}, "generated_at": None, "_missing": True}
    return json.loads(path.read_text(encoding="utf-8"))


def build_all(repo: Path = REPO) -> dict:
    generated_at = datetime.now(UTC).isoformat()
    routes = scan_frontend(repo)
    apis = scan_backend(repo)
    models = scan_models(repo)
    protected = protected_files(repo)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    md = render_code_route_map(routes, apis, protected, generated_at)
    (OUT_DIR / "00_CODE_ROUTE_MAP.md").write_text(md, encoding="utf-8")

    agents_text = (repo / "AGENTS.md").read_text(encoding="utf-8", errors="replace")
    id_state_path = repo / "backend/app/services/identity_account_state.py"
    id_state_doc = ""
    if id_state_path.exists():
        dm = re.search(r'"""(.*?)"""', id_state_path.read_text(encoding="utf-8", errors="replace"), re.DOTALL)
        id_state_doc = dm.group(1) if dm else ""
    report_219 = repo / "开发起步包/219_新HIS源码hisuser库表结构关系值域分析报告.md"
    fx_lines = []
    if report_219.exists():
        fx_lines = [ln for ln in report_219.read_text(encoding="utf-8", errors="replace").splitlines()[:400]
                    if "FXHIS" in ln][:4]
    digest = {
        "schema_version": 1,
        "generated_at": generated_at,
        "source": "AGENTS.md「探库/写 SQL 时的硬约束」（正文唯一来源）+ identity_account_state.py 文档串 + 219 报告",
        "pitfalls": extract_pitfalls(agents_text),
        "universal_keys": UNIVERSAL_KEYS,
        "value_domain_essentials": extract_value_domain_essentials(agents_text),
        "value_domain_lookup_order": VALUE_DOMAIN_LOOKUP_ORDER,
        "fixed_org_fields": extract_fixed_org_fields(agents_text),
        "new_his_schema": extract_fxhis_facts(id_state_doc, fx_lines),
    }
    (OUT_DIR / "01_HOSPITAL_PITFALLS_DIGEST.json").write_text(
        json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")

    doc_index = build_doc_families(load_manifest(repo))
    doc_index["schema_version"] = 1
    doc_index["generated_at"] = generated_at
    (OUT_DIR / "02_DOC_FAMILY_INDEX.json").write_text(
        json.dumps(doc_index, ensure_ascii=False, indent=2), encoding="utf-8")

    index = {
        "generated_at": generated_at,
        "frontend_routes": routes,
        "backend_apis": apis,
        "models": models,
        "docs": _docs_for_query(repo),
    }
    (OUT_DIR / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return {
        "out_dir": str(OUT_DIR.relative_to(repo)),
        "routes": len(routes),
        "apis": len(apis),
        "models": len(models),
        "docs": len(index["docs"]),
        "pitfalls": len(digest["pitfalls"]),
        "map_md_lines": md.count("\n") + 1,
    }


def _docs_for_query(repo: Path) -> list[dict]:
    manifest = load_manifest(repo)
    docs = []
    for path, item in manifest.get("items", {}).items():
        if not path.endswith(".md"):
            continue
        num_m = re.match(r"^开发起步包/(\d{3})_", path)
        docs.append({
            "num": int(num_m.group(1)) if num_m else None,
            "path": path,
            "title": item.get("title") or path,
            "status_hint": item.get("status_hint") or "",
            "artifact_class": item.get("artifact_class") or "",
        })
    docs.sort(key=lambda d: (d["num"] is None, d["num"] or 0, d["path"]))
    return docs


# ---------------------------------------------------------------- 查询

def _match_route(route: dict, kw: str) -> int:
    score = 0
    if kw in route["path"].lower():
        score += 4
    if kw in (route["title"] or "").lower() or kw in route["name"].lower():
        score += 3
    if kw in route["partition"].lower():
        score += 2
    if any(kw in a.lower() for a in route["auths"]) or any(kw in r.lower() for r in route["roles"]):
        score += 2
    if any(kw in m.lower() for m in route["api_modules"]) or kw in route["view_rel"].lower():
        score += 1
    return score


def _match_api(api: dict, kw: str) -> int:
    score = 0
    if kw in api["module"].lower():
        score += 4
    if kw in api["prefix"].lower():
        score += 3
    if any(kw in t.lower() for t in api["tags"]):
        score += 2
    if any(kw in s.lower() for s in api["services"]):
        score += 1
    return score


def _match_doc(doc: dict, kw: str) -> int:
    score = 0
    if kw in doc["path"].lower():
        score += 4
    if kw in doc["title"].lower():
        score += 3
    if kw in doc["status_hint"].lower() or kw in doc["artifact_class"].lower():
        score += 1
    return score


def query_index(index: dict, keyword: str, top_n: int = 5) -> dict:
    """纯逻辑检索：返回每类 Top-N 匹配；中文关键词按原串包含匹配。"""
    kw = keyword.strip().lower()
    if not kw:
        return {"keyword": keyword, "pages": [], "apis": [], "models": [], "docs": []}
    pages = sorted(
        (dict(r, score=s) for r in index.get("frontend_routes", []) if (s := _match_route(r, kw)) > 0),
        key=lambda x: -x["score"])[:top_n]
    apis = sorted(
        (dict(a, score=s) for a in index.get("backend_apis", []) if (s := _match_api(a, kw)) > 0),
        key=lambda x: -x["score"])[:top_n]
    models = sorted(
        ({"module": m["module"], "file": m["file"], "tables": m["tables"][:4],
          "score": 4 if kw in m["module"].lower() else (2 if any(kw in t.lower() for t in m["tables"]) or any(kw in c.lower() for c in m["classes"]) else 0)}
         for m in index.get("models", [])
         if kw in m["module"].lower() or any(kw in t.lower() for t in m["tables"]) or any(kw in c.lower() for c in m["classes"])),
        key=lambda x: -x["score"])[:top_n]
    docs = sorted(
        (dict(d, score=s) for d in index.get("docs", []) if (s := _match_doc(d, kw)) > 0),
        key=lambda x: -x["score"])[:top_n]
    return {"keyword": keyword, "pages": pages, "apis": apis, "models": models, "docs": docs}


def format_query_result(result: dict) -> str:
    lines = [f"关键词：{result['keyword']}"]
    lines.append(f"\n【前端页面 {len(result['pages'])}】")
    lines += [f"  {r['score']}分  {r['path']}  {r['title']}  → {r['view_rel']}  auths={','.join(r['auths']) or '-'}  api={','.join(r['api_modules']) or '-'}"
              for r in result["pages"]] or ["  （无）"]
    lines.append(f"\n【后端 API {len(result['apis'])}】")
    lines += [f"  {a['score']}分  {a['module']}  前缀={a['prefix'] or '-'}  services={','.join(a['services'][:4])}" for a in result["apis"]] or ["  （无）"]
    lines.append(f"\n【模型文件 {len(result['models'])}】")
    lines += [f"  {m['score']}分  {m['module']}  tables={','.join(m['tables']) or '-'}" for m in result["models"]] or ["  （无）"]
    lines.append(f"\n【编号文档 {len(result['docs'])}】")
    lines += [f"  {d['score']}分  {d['path']}  [{d['status_hint'] or d['artifact_class']}]" for d in result["docs"]] or ["  （无）"]
    return "\n".join(lines)


def ensure_cache_ignored(repo: Path = REPO) -> bool:
    gi = repo / ".gitignore"
    if not gi.exists():
        return False
    return GITIGNORE_CACHE_LINE in gi.read_text(encoding="utf-8", errors="replace").splitlines() \
        or any(ln.strip() in ("tools/.cache/", "/tools/.cache") for ln in gi.read_text(encoding="utf-8", errors="replace").splitlines())


# ---------------------------------------------------------------- 任务包（--pack）

PACK_SCHEMA_VERSION = 1
PACK_LIMITS = {"pages": 8, "apis": 10, "models": 6, "tests": 10, "pitfalls": 5, "docs": 6}
PACK_MAX_BYTES = 64 * 1024


def normalize_pack_keyword(keyword: str) -> list[str]:
    """关键词归一：小写、连字符/下划线互相归一，返回用于匹配的变体列表。"""
    kw = (keyword or "").strip().lower()
    if not kw:
        return []
    variants = [kw, kw.replace("-", "_"), kw.replace("_", "-")]
    seen, out = set(), []
    for v in variants:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


def _pack_match(scores: list[tuple[int, str]], kw_variants: list[str]) -> int:
    """条目最佳匹配分：任一变体命中取最高分。"""
    best = 0
    for v in kw_variants:
        for s, hay in scores:
            if v in hay:
                best = max(best, s)
    return best


def _stable_take(items: list[dict], limit: int) -> list[dict]:
    items.sort(key=lambda x: (-x.get("score", 0), str(x.get("path") or x.get("module") or x.get("file") or "")))
    return items[:limit]


def build_pack(repo: Path, keyword: str, index: dict | None = None) -> dict:
    """构建单关键词任务包：路由/权限、API、前后端文件、service/model、测试、坑位。

    纯读缓存与源码路径，不打包文件内容；未命中返回空结果（各列表为空）。
    """
    kw_variants = normalize_pack_keyword(keyword)
    pack = {
        "schema_version": PACK_SCHEMA_VERSION,
        "kind": "task_pack",
        "keyword": keyword,
        "keyword_variants": kw_variants,
        "generated_at": datetime.now(UTC).isoformat(),
        "matched": bool(kw_variants),
        "pages": [], "apis": [], "models": [], "tests": [], "docs": [], "pitfalls": [],
        "notes": [],
    }
    if not kw_variants:
        pack["notes"].append("空关键词：返回空任务包")
        return pack

    if index is None:
        idx_path = OUT_DIR / "index.json"
        if not idx_path.exists():
            build_all(repo)
        index = json.loads(idx_path.read_text(encoding="utf-8"))

    # 源码指纹（manifest 时间 + git HEAD，均可能缺失）
    manifest = load_manifest(repo)
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(repo),
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        head = ""
    pack["source_fingerprint"] = {
        "git_head": head or None,
        "manifest_generated_at": manifest.get("generated_at"),
    }

    # 路由/权限
    pages = []
    linked_modules: set[str] = set()
    for r in index.get("frontend_routes", []):
        score = max(
            _pack_match([(4, r["path"].lower()), (3, (r["title"] or "").lower()), (3, r["name"].lower()),
                         (2, r["partition"].lower()), (1, r["view_rel"].lower())], kw_variants),
            _pack_match([(2, a.lower()) for a in r["auths"]], kw_variants),
        )
        if score > 0:
            pages.append({"score": score, "path": r["path"], "name": r["name"], "title": r["title"],
                          "view_rel": r["view_rel"], "auths": r["auths"], "roles": r["roles"],
                          "api_modules": r["api_modules"]})
    pack["pages"] = _stable_take(pages, PACK_LIMITS["pages"])
    for p in pack["pages"]:
        linked_modules.update(p["api_modules"])

    # 后端 API（含路由 api_modules 联动 + 关键词首段精确等同模块名，如 ai-sql→ai）
    api_by_module = {a["module"]: a for a in index.get("backend_apis", [])}
    apis = []
    first_seg = re.split(r"[-_]", (keyword or "").strip().lower())[0] if (keyword or "").strip() else ""
    for a in index.get("backend_apis", []):
        seg_score = 3 if first_seg and len(first_seg) >= 2 and a["module"].lower() == first_seg else 0
        score = max(
            _pack_match([(4, a["module"].lower()), (3, (a["prefix"] or "").lower())], kw_variants),
            _pack_match([(2, t.lower()) for t in a["tags"]], kw_variants),
            _pack_match([(1, s.lower()) for s in a["services"]], kw_variants),
            seg_score,
        )
        if score > 0:
            apis.append({"score": score, "module": a["module"], "file": a.get("file") or "",
                         "prefix": a["prefix"], "tags": a["tags"][:6], "services": a["services"][:8]})
    for mod in sorted(linked_modules - {a["module"] for a in apis}):
        a = api_by_module.get(mod)
        if a:
            apis.append({"score": 1, "module": a["module"], "file": a.get("file") or "",
                         "prefix": a["prefix"], "tags": a["tags"][:6], "services": a["services"][:8]})
    pack["apis"] = _stable_take(apis, PACK_LIMITS["apis"])

    # 模型/表
    models = []
    for m in index.get("models", []):
        score = max(
            _pack_match([(4, m["module"].lower()), (1, m["file"].lower())], kw_variants),
            _pack_match([(2, t.lower()) for t in m["tables"]], kw_variants),
            _pack_match([(2, c.lower()) for c in m["classes"]], kw_variants),
        )
        if score > 0:
            models.append({"score": score, "module": m["module"], "file": m["file"],
                           "tables": m["tables"][:8]})
    pack["models"] = _stable_take(models, PACK_LIMITS["models"])

    # 前后端文件清单（路由视图 + 前端 API 层文件 + API/模型文件，去重）
    files: dict[str, int] = {}
    for p in pack["pages"]:
        if p["view_rel"]:
            files[p["view_rel"]] = max(files.get(p["view_rel"], 0), p["score"])
        for mod in p["api_modules"]:
            fe_api = f"frontend/src/api/{mod}.ts"
            if (repo / fe_api).is_file():
                files[fe_api] = max(files.get(fe_api, 0), p["score"])
    for a in pack["apis"]:
        if a["file"]:
            files[a["file"]] = max(files.get(a["file"], 0), a["score"])
    for m in pack["models"]:
        files[m["file"]] = max(files.get(m["file"], 0), m["score"])
    pack["files"] = sorted(files, key=lambda f: -files[f])[:20]

    # 相关测试（实扫 backend/tests 与 frontend/tests；路径+文件名归一匹配）
    tests = []
    seen_tests: set[str] = set()
    for tdir in (repo / "backend" / "tests", repo / "frontend" / "tests"):
        if not tdir.is_dir():
            continue
        for f in sorted(tdir.iterdir()):
            if f.suffix not in (".py", ".ts") or not f.is_file():
                continue
            rel = f.relative_to(repo).as_posix().lower()
            if rel in seen_tests:
                continue
            seen_tests.add(rel)
            score = _pack_match([(4, f.name.lower()), (2, rel)], kw_variants)
            if score > 0:
                tests.append({"score": score, "path": f.relative_to(repo).as_posix()})
    pack["tests"] = _stable_take(tests, PACK_LIMITS["tests"])

    # 编号文档
    docs = []
    for d in index.get("docs", []):
        score = _pack_match([(4, d["path"].lower()), (3, (d["title"] or "").lower())], kw_variants)
        if score > 0:
            docs.append({"score": score, "num": d["num"], "path": d["path"], "title": d["title"]})
    pack["docs"] = _stable_take(docs, PACK_LIMITS["docs"])

    # 坑位（01 digest：按 title/detail 匹配）
    digest_path = OUT_DIR / "01_HOSPITAL_PITFALLS_DIGEST.json"
    if digest_path.exists():
        digest = json.loads(digest_path.read_text(encoding="utf-8"))
        pits = []
        for pit in digest.get("pitfalls", []):
            score = _pack_match([(3, pit.get("title", "").lower()),
                                 (2, pit.get("detail", "").lower())], kw_variants)
            if score > 0:
                pits.append({"score": score, "no": pit["no"], "title": pit["title"], "detail": pit["detail"]})
        pack["pitfalls"] = _stable_take(pits, PACK_LIMITS["pitfalls"])

    # 输出预算（JSON 字节上限，超限截断附加类）
    total = len(json.dumps(pack, ensure_ascii=False).encode("utf-8"))
    if total > PACK_MAX_BYTES:
        for key in ("docs", "tests", "models", "apis", "pages", "pitfalls"):
            if not pack.get(key) or total <= PACK_MAX_BYTES:
                continue
            dropped = pack[key]
            pack[key] = pack[key][:max(1, len(dropped) // 2)]
            pack["notes"].append(f"输出预算截断：{key} {len(dropped)}→{len(pack[key])}")
            total = len(json.dumps(pack, ensure_ascii=False).encode("utf-8"))
    return pack


def format_pack(pack: dict) -> str:
    """任务包 Markdown 精简渲染。"""
    lines = [f"# 任务包：{pack['keyword']}（schema v{pack['schema_version']}）"]
    if not pack.get("matched"):
        lines.append("未命中任何条目：返回空任务包（未找到与关键词匹配的路由/API/模型/文档）。")
        return "\n".join(lines)
    fp = pack.get("source_fingerprint") or {}
    lines.append(f"生成：{pack['generated_at']}｜指纹：git={fp.get('git_head') or '-'} manifest={fp.get('manifest_generated_at') or '-'}")
    lines.append(f"\n## 前端页面（{len(pack['pages'])}，含权限）")
    for p in pack["pages"]:
        lines.append(f"- {p['score']}分 {p['path']} [{p['title']}] auths={','.join(p['auths']) or '-'} roles={','.join(p['roles']) or '-'} api={','.join(p['api_modules']) or '-'}")
    lines.append(f"\n## 后端 API（{len(pack['apis'])}）")
    for a in pack["apis"]:
        lines.append(f"- {a['score']}分 {a['module']} 前缀={a['prefix'] or '-'} services={','.join(a['services'][:4]) or '-'}")
    lines.append(f"\n## 模型/表（{len(pack['models'])}）")
    for m in pack["models"]:
        lines.append(f"- {m['score']}分 {m['module']} tables={','.join(m['tables'][:4]) or '-'}")
    lines.append(f"\n## 相关文件（{len(pack.get('files', []))}）")
    lines += [f"- {f}" for f in pack.get("files", [])]
    lines.append(f"\n## 相关测试（{len(pack['tests'])}）")
    lines += [f"- {t['path']}" for t in pack["tests"]]
    lines.append(f"\n## 编号文档（{len(pack['docs'])}）")
    lines += [f"- {d['path']}" for d in pack["docs"]]
    lines.append(f"\n## 必读坑位（{len(pack['pitfalls'])}）")
    lines += [f"- {p['no']}. {p['title']}：{p['detail'][:160]}" for p in pack["pitfalls"]]
    if pack.get("notes"):
        lines.append("\n## 备注")
        lines += [f"- {n}" for n in pack["notes"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI 极简导航包生成与检索")
    parser.add_argument("--build", action="store_true", help="扫描并生成导航缓存")
    parser.add_argument("--query", metavar="KEYWORD", help="按关键词检索前端页面/后端路由/模型/文档")
    parser.add_argument("--pack", metavar="KEYWORD", help="按关键词生成任务包（路由/权限/API/文件/测试/坑位）")
    parser.add_argument("--json", action="store_true", help="查询/任务包结果输出 JSON")
    parser.add_argument("--repo", default=str(REPO))
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"[error] --repo 不存在：{repo}", file=sys.stderr)
        return 2
    if not ensure_cache_ignored(repo):
        print("[warn] .gitignore 未忽略 /tools/.cache/ —— 产物可能误入 git", file=sys.stderr)

    if args.build:
        summary = build_all(repo)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    if args.query:
        idx_path = OUT_DIR / "index.json"
        if not idx_path.exists():
            build_all(repo)
        index = json.loads(idx_path.read_text(encoding="utf-8"))
        result = query_index(index, args.query)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(format_query_result(result))
        return 0
    if args.pack:
        idx_path = OUT_DIR / "index.json"
        if not idx_path.exists():
            build_all(repo)
        index = json.loads(idx_path.read_text(encoding="utf-8"))
        pack = build_pack(repo, args.pack, index=index)
        if args.json:
            print(json.dumps(pack, ensure_ascii=False, indent=1))
        else:
            print(format_pack(pack))
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

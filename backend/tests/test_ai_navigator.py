"""PKG-DAY1 T2：tools/ai_navigator.py 纯逻辑单测。

- 加载方式照抄 tests/test_harvest_r188_lowload.py 的 spec_from_file_location 模式；
- 不连数据库、不要求 APP_TEST_DB_URL（conftest _PURE_LOGIC_FILES 根级白名单）；
- 仓库真实文件的断言（AGENTS.md 9 条硬约束、00 地图 ≤250 行）是 T2 验收条件。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

SPEC = importlib.util.spec_from_file_location("ai_navigator", REPO / "tools" / "ai_navigator.py")
nav = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nav)

ROUTER_OBJECT_STYLE = """
const Layout = () => import("@/layout/index.vue");

export default {
  path: "/identity",
  name: "Identity",
  component: Layout,
  redirect: "/identity/persons",
  meta: { icon: "ep/user", title: "人员与权限", rank: 50 },
  children: [
    {
      path: "/identity/persons",
      name: "IdentityPersons",
      component: () => import("@/views/identity/persons/index.vue"),
      meta: {
        title: "人员管理",
        showLink: true,
        auths: ["identity.person.view"]
      }
    },
    {
      path: "/identity/roles",
      name: "IdentityRoles",
      component: () => import("@/views/identity/roles/index.vue"),
      meta: {
        title: "平台角色权限",
        roles: ["identity_admin", "platform_admin"],
        auths: ["identity.role.manage", "identity.role.grant"]
      }
    }
  ]
} satisfies RouteConfigsTable;
"""

ROUTER_ARRAY_STYLE = """
export default [
  {
    path: "/login",
    name: "Login",
    component: () => import("@/views/login/index.vue"),
    meta: { title: "登录", showLink: false }
  },
  {
    path: "/redirect",
    component: Layout,
    meta: { title: "加载中...", showLink: false },
    children: [
      {
        path: "/redirect/:path(.*)",
        name: "Redirect",
        component: () => import("@/layout/redirect.vue")
      }
    ]
  }
] satisfies Array<RouteConfigsTable>;
"""

API_MODULE_SAMPLE = '''
from ...core.db import get_db
from ...services.query_gate import evaluate_query_gate
from ...services.query_intake import ingest_query
from ...services import effective_permissions
from ...models.query_asset import AssetQuery

router = APIRouter(
    prefix="/api/v1/queries",
    tags=["queries"],
)

@router.get("/definitions")
def list_defs(db: Session = Depends(get_db)):
    return {}
'''

AGENTS_SAMPLE = """# AGENTS

## 探库/写 SQL 时的硬约束（高代价易错点）

不读会静默出错的事实：

1. **本机不直连业务源库**，使用平台登记的受控连接器。
   - 子要点：跳板机说明见 48 号文档。

2. **源库 Oracle 旧版**：oracledb 必须 thick 模式，否则 DPY-3010；旧版不支持 FETCH FIRST。

3. **`HIS.LAB_RESULT` 约 1 亿行**，查询必须用 TEST_NO 子查询限定。

## 下一个章节
"""


def test_parse_router_module_object_style():
    parsed = nav.parse_router_module(ROUTER_OBJECT_STYLE, "identity.ts")
    assert parsed["partition"] == "人员与权限"
    assert parsed["partition_path"] == "/identity"
    assert len(parsed["routes"]) == 2
    persons = parsed["routes"][0]
    assert persons["path"] == "/identity/persons"
    assert persons["view"] == "@/views/identity/persons/index.vue"
    assert persons["title"] == "人员管理"
    assert persons["auths"] == ["identity.person.view"]
    assert persons["show_link"] is True
    roles = parsed["routes"][1]
    assert roles["roles"] == ["identity_admin", "platform_admin"]
    assert roles["auths"] == ["identity.role.manage", "identity.role.grant"]


def test_parse_router_module_array_style_and_missing_meta():
    parsed = nav.parse_router_module(ROUTER_ARRAY_STYLE, "remaining.ts")
    # 数组式无分区对象 → 回退分区名带模块文件名
    assert "remaining.ts" in parsed["partition"]
    assert len(parsed["routes"]) == 2
    login = parsed["routes"][0]
    assert login["title"] == "登录"
    assert login["auths"] == []
    assert login["show_link"] is False
    redirect = parsed["routes"][1]
    assert redirect["path"] == "/redirect/:path(.*)"
    assert redirect["title"] == ""  # 无 meta → 标题为空，渲染时回退 name


def test_view_api_modules_dedupe_and_order():
    source = """
    import { getPersons } from "@/api/identity";
    import { getRoles } from "@/api/identity";
    import { getDict } from "@/api/dict";
    const lazy = () => import("@/api/query-center");
    """
    assert nav.view_api_modules(source) == ["identity", "dict", "query-center"]


def test_parse_api_module_multiline_router_and_services():
    api = nav.parse_api_module(API_MODULE_SAMPLE, "queries.py")
    assert api["module"] == "queries"
    assert api["prefix"] == "/api/v1/queries"
    assert api["tags"] == ["queries"]
    # 带模块导入 + 裸包导入（小写子模块）都应捕获；models 导入不算 service
    assert api["services"] == ["query_gate", "query_intake", "effective_permissions"]


def test_extract_pitfalls_synthetic():
    items = nav.extract_pitfalls(AGENTS_SAMPLE)
    assert [i["no"] for i in items] == [1, 2, 3]
    assert items[0]["title"] == "本机不直连业务源库"
    # 子要点应并入 detail（不丢失跳板机提示）
    assert "48 号文档" in items[0]["detail"]
    assert "DPY-3010" in items[1]["detail"]


def test_extract_pitfalls_real_agents_md_nine_items():
    agents = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    items = nav.extract_pitfalls(agents)
    assert len(items) == 9
    joined = " ".join(i["detail"] for i in items)
    assert "LAB_RESULT" in joined
    assert "OPER_ID" in joined
    assert "EXAM_CLASS" in joined
    assert "DISCHARGE_DISPOSITION" in joined
    assert "EXAM_NO" in joined
    # 万能主键与值域要点
    assert nav.UNIVERSAL_KEYS["住院"] == "PATIENT_ID + VISIT_ID"
    essentials = nav.extract_value_domain_essentials(agents)
    topics = {e["topic"] for e in essentials}
    assert any("离院方式" in t for t in topics)
    assert any("4=非医嘱离院" in e["fact"] for e in essentials)
    fields = nav.extract_fixed_org_fields(agents)
    assert fields.get("ORG_CODE") == "49557032X"
    assert fields.get("ORG_NAME") == "山东省第二人民医院"


def test_build_doc_families_bucketing_and_archive_exclusion():
    manifest = {
        "generated_at": "2026-11-09T00:00:00+00:00",
        "items": {
            "INDEX.md": {"artifact_class": "启动与规则", "mtime": "t1"},
            "AGENTS.md": {"artifact_class": "启动与规则", "mtime": "t2"},
            "开发起步包/README.md": {"artifact_class": "编号目录", "mtime": "t3"},
            "开发起步包/55_系统未完成事项统一执行计划.md": {"artifact_class": "未完成入口", "mtime": "t4"},
            "开发起步包/204_启动入口与文档分层整理及持续维护执行计划.md": {"artifact_class": "模块计划", "mtime": "t5"},
            "开发起步包/215_系统可扩展性与工程治理改进执行计划.md": {"status_hint": "在途", "mtime": "t6"},
            "开发起步包/221_嘉和电子病历值域活源采集记录.md": {"artifact_class": "记录", "mtime": "t7"},
            "开发起步包/203_系统真实剩余工作与长周期连续执行计划.md": {"artifact_class": "旧计划", "mtime": "t8"},
            "开发起步包/_archive/210_旧.md": {"artifact_class": "历史归档", "mtime": "t9"},
            "开发起步包/数据资产_资产包/catalog.json": {"artifact_class": "机器资产", "mtime": "t10"},
            "开发起步包/_archive/数据资产_旧包/x.json": {"artifact_class": "历史归档", "mtime": "t11"},
        },
    }
    families = nav.build_doc_families(manifest)["families"]
    paths_authority = [e["path"] for e in families["authority_entries"]]
    assert "开发起步包/README.md" in paths_authority
    assert "开发起步包/55_系统未完成事项统一执行计划.md" in paths_authority
    plan_nums = [p["num"] for p in families["module_plans_204_221"]]
    assert plan_nums == [204, 215, 221]  # 203 不在 204~221；_archive 排除
    assert any(p["status_hint"] == "在途" for p in families["module_plans_204_221"])
    pkg_paths = [p["path"] for p in families["machine_asset_packages"]]
    assert pkg_paths == ["开发起步包/数据资产_资产包/catalog.json"]  # _archive 资产包排除


def test_query_index_ranking_and_topn():
    index = {
        "frontend_routes": [
            {"partition": "数据查询", "path": "/query/ai-sql", "name": "AiSql", "view_rel": "frontend/src/views/asset/ai-sql/index.vue",
             "title": "AI 取数", "auths": ["query.ai"], "roles": [], "api_modules": ["query-center"], "show_link": True},
            {"partition": "人员与权限", "path": "/identity/persons", "name": "IdentityPersons", "view_rel": "frontend/src/views/identity/persons/index.vue",
             "title": "人员管理", "auths": ["identity.person.view"], "roles": [], "api_modules": ["identity"], "show_link": True},
            {"partition": "其他", "path": "/x/y", "name": "XY", "view_rel": "frontend/src/views/x/y/index.vue",
             "title": "无关", "auths": [], "roles": [], "api_modules": [], "show_link": True},
        ],
        "backend_apis": [
            {"module": "queries", "prefix": "/api/v1/queries", "tags": ["queries"], "file": "backend/app/api/v1/queries.py", "services": ["query_gate"]},
        ],
        "models": [
            {"module": "query_asset", "file": "backend/app/models/query_asset.py", "tables": ["asset_query_asset"], "classes": ["AssetQuery"]},
        ],
        "docs": [
            {"num": 149, "path": "开发起步包/149_病案首页关键值域.md", "title": "值域", "status_hint": "在途", "artifact_class": "口径"},
        ],
    }
    result = nav.query_index(index, "ai-sql")
    assert [p["path"] for p in result["pages"]] == ["/query/ai-sql"]
    assert result["pages"][0]["score"] >= 4
    # 中文关键词命中标题/分区
    result_cn = nav.query_index(index, "人员")
    assert [p["path"] for p in result_cn["pages"]] == ["/identity/persons"]
    # 未知关键词与空关键词都安全
    assert nav.query_index(index, "zzz不存在的关键词")["pages"] == []
    empty = nav.query_index(index, "  ")
    assert empty["pages"] == [] and empty["docs"] == []


def test_build_all_on_real_repo_acceptance():
    """T2 验收级集成（只读扫描仓库 + 写 gitignored 缓存目录）。"""
    summary = nav.build_all(REPO)
    out = REPO / "tools/.cache/ai_nav"
    assert (out / "00_CODE_ROUTE_MAP.md").exists()
    assert (out / "01_HOSPITAL_PITFALLS_DIGEST.json").exists()
    assert (out / "02_DOC_FAMILY_INDEX.json").exists()
    # 00 地图必须 ≤250 行；13 个保护文件全部列入
    md = (out / "00_CODE_ROUTE_MAP.md").read_text(encoding="utf-8")
    assert md.count("\n") + 1 <= 250, f"00_CODE_ROUTE_MAP.md 超行数预算：{md.count(chr(10)) + 1}"
    for protected in nav.protected_files(REPO):
        assert protected in md
    # 陷阱摘要 = 9 条硬约束 + 值域查找顺序 + FXHIS 事实
    digest = json.loads((out / "01_HOSPITAL_PITFALLS_DIGEST.json").read_text(encoding="utf-8"))
    assert len(digest["pitfalls"]) == 9
    assert digest["new_his_schema"]["product_schema"] == "FXHIS"
    assert digest["value_domain_essentials"]
    # 真实仓库查询：ai-sql 页面与 value_domains 文档可秒级命中
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    hit = nav.query_index(index, "ai-sql")
    assert any(p["view_rel"].endswith("asset/ai-sql/index.vue") for p in hit["pages"])
    hit_vd = nav.query_index(index, "value_domains")
    assert hit_vd["pages"] or hit_vd["docs"] or hit_vd["apis"]
    # 前端路由与后端 API 都有产出
    assert summary["routes"] >= 40
    assert summary["apis"] >= 30


# ---------- PKG-DAY2-PRO S0-3：--pack 任务包 ----------

class TestPackKeyword:
    """--pack：ai-sql 完整映射、value-domains 隔离、空命中/预算/稳定性。"""

    def _load_index(self):
        idx_path = nav.OUT_DIR / "index.json"
        if not idx_path.exists():
            nav.build_all(REPO)
        return json.loads(idx_path.read_text(encoding="utf-8"))

    def test_pack_ai_sql_maps_full_chain(self):
        pack = nav.build_pack(REPO, "ai-sql", index=self._load_index())
        assert pack["matched"] and pack["schema_version"] == nav.PACK_SCHEMA_VERSION
        assert any(p["path"] == "/asset/ai-sql" for p in pack["pages"])
        assert any("ai.context.read" in p["auths"] for p in pack["pages"])
        assert any(a["module"] == "ai" for a in pack["apis"]), "关键词首段应命中后端 ai 模块"
        assert any(f.endswith("asset/ai-sql/index.vue") for f in pack["files"])
        assert any(f.endswith("api/asset.ts") for f in pack["files"])
        assert any("test_ai_sql" in t["path"] for t in pack["tests"])

    def test_pack_value_domains_isolated(self):
        pack = nav.build_pack(REPO, "value-domains", index=self._load_index())
        mods = [a["module"] for a in pack["apis"]]
        assert mods and all(m == "value_domains" for m in mods), "不得串到 ai/其他模块"
        assert any(m["module"] == "value_domain" for m in pack["models"])
        assert any(p["path"] == "/value-domains" for p in pack["pages"])

    def test_pack_empty_unknown_budget_stable(self):
        idx = self._load_index()
        blank = nav.build_pack(REPO, "", index=idx)
        assert not blank["matched"] and not blank["pages"] and blank["notes"]
        void = nav.build_pack(REPO, "zzz-void-keyword", index=idx)
        assert void["matched"] and not void["pages"] and not void["apis"]
        p1 = nav.build_pack(REPO, "ai-sql", index=idx)
        p2 = nav.build_pack(REPO, "ai-sql", index=idx)
        p1.pop("generated_at"), p2.pop("generated_at")
        assert json.dumps(p1, sort_keys=True) == json.dumps(p2, sort_keys=True)
        assert len(json.dumps(p1, ensure_ascii=False).encode("utf-8")) <= nav.PACK_MAX_BYTES
        # 连字符/下划线归一等价
        assert nav.normalize_pack_keyword("value_domains")[1] == "value-domains"

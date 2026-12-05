/**
 * PKG-POLISH-1 前端行为测试（≥10 例）。
 *
 * 覆盖：
 *  1. 6 个曾漏 import RePageHeader 的页面真实挂载后页头标题与 #actions 按钮可见
 *     （governance-workbench / relation-review / relation-recipes / ai-context /
 *      identity-authorizations / ops-tools）；
 *  2. 表详情页中文治理成果可视化：标题带中文表名、副标题优先业务描述、
 *     基本信息卡（中文表名/业务描述/所属系统）、字段列表【中文名称】列与
 *     综合业务说明列（值域提示 + 敏感徽章）、本地搜索支持中文名/业务说明；
 *  3. AI 伴随抽屉 Auto-Brief on Open：autoBriefOnContext 下打开即预填起点表并
 *     自动触发围绕焦点表的速览问答；未开启或已提问时不打扰。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";
import { storageLocal } from "@pureadmin/utils";
import { perms } from "@/directives/perms";

const mockAsset = vi.hoisted(() => ({
  // 表详情链路
  getTableDetail: vi.fn(),
  getTableColumns: vi.fn(),
  getTableRelations: vi.fn(),
  getGraphNeighbors: vi.fn(),
  listValueDomains: vi.fn(),
  updateTableAnnotation: vi.fn(),
  updateColumnAnnotation: vi.fn(),
  // AI 问答
  askAsset: vi.fn(),
  dispatchAiTool: vi.fn(),
  getSystemDialect: vi.fn(),
  getTables: vi.fn(),
  listSystems: vi.fn(),
  // ai-context 页
  getAiSystemContext: vi.fn(),
  exportContext: vi.fn(),
  // relation-review 页
  getRelationReviews: vi.fn(),
  getRelationsList: vi.fn(),
  getRelationListCounts: vi.fn(),
  getRelationFieldMappings: vi.fn(),
  getRelationFieldMappingsFor: vi.fn(),
  approveRelationReview: vi.fn(),
  approveRelationReviewRisk: vi.fn(),
  batchReviewRelations: vi.fn(),
  rejectRelationReview: vi.fn(),
  legacyReviewRelation: vi.fn(),
  updateRelation: vi.fn(),
  getRelationRiskBuckets: vi.fn(),
  getRelationReviewsRisk: vi.fn(),
  getRelationHitRates: vi.fn(),
  // 治理工作台子组件
  listValueDomainColumnGroups: vi.fn(),
  getValueDomainDetail: vi.fn(),
  batchConfirmValueDomains: vi.fn(),
  resolveValueDomainConflict: vi.fn()
}));
const mockRecipes = vi.hoisted(() => ({
  listRecipes: vi.fn(),
  listRecipeVersions: vi.fn(),
  getRecipeVersion: vi.fn(),
  generateRecipeSql: vi.fn(),
  validateRecipeDraft: vi.fn()
}));
const mockPerms = vi.hoisted(() => ({
  getUserRoles: vi.fn(),
  getUserPermissions: vi.fn(),
  getPermissionRoles: vi.fn(),
  getPermissionApiKeys: vi.fn(),
  getPermissionAuditLogs: vi.fn(),
  bindPermissionApiKey: vi.fn(),
  replaceUserRoles: vi.fn()
}));
const mockOps = vi.hoisted(() => ({ getOpsTools: vi.fn(), upsertOpsTool: vi.fn() }));
const mockDs = vi.hoisted(() => ({
  listClassificationsPaged: vi.fn(),
  getClassificationSummary: vi.fn(),
  batchProposeClassifications: vi.fn(),
  batchReviewClassifications: vi.fn()
}));

const mockRoute = vi.hoisted(() => ({
  params: {} as Record<string, string>,
  query: {} as Record<string, unknown>,
  path: "/asset/tables"
}));
const routerMock = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));

vi.mock("vue-router", async (importOriginal) => {
  const orig = (await importOriginal<Record<string, unknown>>());
  return { ...orig, useRoute: () => mockRoute, useRouter: () => routerMock };
});
vi.mock("@/api/asset", async (importOriginal) => ({
  ...((await importOriginal<Record<string, unknown>>()) as Record<string, unknown>),
  ...mockAsset
}));
vi.mock("@/api/recipes", async (importOriginal) => ({
  ...((await importOriginal<Record<string, unknown>>()) as Record<string, unknown>),
  ...mockRecipes
}));
vi.mock("@/api/permissions", async (importOriginal) => ({
  ...((await importOriginal<Record<string, unknown>>()) as Record<string, unknown>),
  ...mockPerms
}));
vi.mock("@/api/ops", async (importOriginal) => ({
  ...((await importOriginal<Record<string, unknown>>()) as Record<string, unknown>),
  ...mockOps
}));
vi.mock("@/api/datasets", async (importOriginal) => ({
  ...((await importOriginal<Record<string, unknown>>()) as Record<string, unknown>),
  ...mockDs
}));

import ElementPlus from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import GovernanceWorkbench from "@/views/asset/governance-workbench/index.vue";
import RelationReviewPage from "@/views/asset/relation-review/index.vue";
import RelationRecipesPage from "@/views/asset/relation-recipes/index.vue";
import AiContextPage from "@/views/asset/ai-context/index.vue";
import AuthorizationsPage from "@/views/identity/authorizations/index.vue";
import OpsToolsPage from "@/views/ops/tools/index.vue";
import TableDetailPage from "@/views/asset/table-detail/index.vue";
import ReAiCopilotInline from "@/views/asset/ai-sql/components/ReAiCopilotInline.vue";

const ok = (data: unknown) => ({ data });

const GRANT_ALL = [
  "asset.relation.review",
  "asset.relation.view",
  "asset.ai_context.view",
  "recipe.create",
  "ops.tool.manage",
  "ai.context.read",
  "asset.annotation"
];

function grantAll() {
  storageLocal().setItem("user-info", {
    accessToken: "t",
    expires: Date.now() + 3600_000,
    permissions: ["*"],
    roles: ["platform_admin"],
    username: "tester"
  });
  const u = useUserStoreHook();
  u.SET_ROLES(["platform_admin"]);
  u.SET_PERMS(GRANT_ALL);
}

function mountPage(component: new () => unknown) {
  return mount(component as never, {
    global: { plugins: [createPinia(), ElementPlus], directives: { perms } }
  });
}

const TABLE_DETAIL_FIXTURE = {
  system_code: "DATA_CENTER",
  source_code: "ods_8_216",
  schema_name: "R1",
  table_name: "VISITS",
  table_name_cn: "病案首页",
  table_role: "fact",
  comment: "住院病案首页",
  business_desc_cn: "住院病案首页主表，含离院方式与费用汇总",
  column_count: 3,
  column_count_actual: 3,
  domain: "病案",
  source: "ods_8_216",
  row_count_stats: "~10万",
  grain: "一次住院",
  pk: "PATIENT_ID+VISIT_ID",
  confidence: "A",
  note: null,
  relation_count: 2,
  include_status: "included",
  review_status: "reviewed"
};

const COLUMNS_FIXTURE = [
  {
    column_id: 1,
    column_name: "PATIENT_ID",
    column_name_cn: "患者编号",
    data_type: "VARCHAR2",
    length: 20,
    nullable: "N",
    comment: "患者ID",
    business_desc_cn: "全院唯一患者主索引",
    value_desc_cn: null,
    is_sensitive: true
  },
  {
    column_id: 2,
    column_name: "DISCHARGE_DISPOSITION",
    column_name_cn: "离院方式",
    data_type: "NUMBER",
    length: 2,
    nullable: "Y",
    comment: "离院方式",
    business_desc_cn: null,
    value_desc_cn: "4=非医嘱离院 5=死亡",
    is_sensitive: false
  }
];

async function mountTableDetail() {
  mockAsset.getTableDetail.mockResolvedValue(ok(TABLE_DETAIL_FIXTURE));
  mockAsset.getTableColumns.mockResolvedValue(ok(COLUMNS_FIXTURE));
  mockAsset.getTableRelations.mockResolvedValue(ok([]));
  mockAsset.getGraphNeighbors.mockResolvedValue(ok({ nodes: [], edges: [], meta: {} }));
  mockAsset.listValueDomains.mockResolvedValue(ok({ items: [], total: 0 }));
  mockRoute.params = { schema: "R1", table: "VISITS" };
  mockRoute.query = {};
  const wrapper = mountPage(TableDetailPage);
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  grantAll();
  // 各页空数据默认值（挂载即请求的接口全部给最小成功响应）
  mockDs.listClassificationsPaged.mockResolvedValue(ok({ items: [], total: 0 }));
  mockDs.getClassificationSummary.mockResolvedValue(ok({}));
  mockAsset.listValueDomainColumnGroups.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.getRelationRiskBuckets.mockResolvedValue(ok({ buckets: [], stats: {} }));
  mockAsset.getRelationReviewsRisk.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.getRelationReviews.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.getRelationsList.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.getRelationListCounts.mockResolvedValue(ok({}));
  mockAsset.listSystems.mockResolvedValue(ok([]));
  mockAsset.getTables.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.getAiSystemContext.mockResolvedValue(ok({ systems: [] }));
  mockRecipes.listRecipes.mockResolvedValue(ok({ items: [], total: 0 }));
  mockRecipes.listRecipeVersions.mockResolvedValue(ok({ items: [], total: 0 }));
  mockPerms.getUserRoles.mockResolvedValue(ok([]));
  mockPerms.getUserPermissions.mockResolvedValue(ok({ roles: [], permissions: [] }));
  mockPerms.getPermissionRoles.mockResolvedValue(ok([]));
  mockPerms.getPermissionApiKeys.mockResolvedValue(ok([]));
  mockPerms.getPermissionAuditLogs.mockResolvedValue(ok([]));
  mockOps.getOpsTools.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.getSystemDialect.mockResolvedValue(ok({ dialect: "oracle", dialect_origin: "default" }));
  mockRoute.params = {};
  mockRoute.query = {};
  mockRoute.path = "/";
});

describe("PKG-POLISH-1：6 页 RePageHeader 漏导入修复（页头与按钮不再隐身）", () => {
  it("P1-01 治理快审工作台：页头标题与操作按钮真实渲染", async () => {
    mockRoute.path = "/asset/governance-workbench";
    const wrapper = await mountPage(GovernanceWorkbench);
    await flushPromises();
    expect(wrapper.text()).toContain("治理快审工作台");
    expect(wrapper.find(".re-page-header, [class*='page-header']").exists()).toBe(true);
  });

  it("P1-02 关系复核中心：页头 +【按风险三桶快审】与【验证统计】按钮可见", async () => {
    mockRoute.path = "/asset/relation-review";
    const wrapper = await mountPage(RelationReviewPage);
    await flushPromises();
    expect(wrapper.text()).toContain("关系复核中心");
    expect(wrapper.text()).toContain("按风险三桶快审");
    expect(wrapper.text()).toContain("验证统计");
    expect(wrapper.find('[data-testid="rel-goto-risk-wb"]').exists()).toBe(true);
  });

  it("P1-03 关系配方库：页头标题与操作按钮可见", async () => {
    mockRoute.path = "/asset/relation-recipes";
    const wrapper = await mountPage(RelationRecipesPage);
    await flushPromises();
    expect(wrapper.text()).toContain("关系配方库");
    const buttons = wrapper.findAll("button").map(b => b.text());
    expect(buttons.some(t => t.includes("新建草稿"))).toBe(true);
  });

  it("P1-04 AI 上下文导出：页头标题渲染", async () => {
    mockRoute.path = "/asset/ai-context";
    const wrapper = await mountPage(AiContextPage);
    await flushPromises();
    expect(wrapper.text()).toContain("AI 上下文导出");
    expect(wrapper.text()).toContain("导出内容不含患者数据");
  });

  it("P1-05 人员授权与 Token 绑定：页头标题与刷新按钮可见", async () => {
    mockRoute.path = "/identity/authorizations";
    const wrapper = await mountPage(AuthorizationsPage);
    await flushPromises();
    expect(wrapper.text()).toContain("人员授权与 Token 绑定");
    const buttons = wrapper.findAll("button").map(b => b.text());
    expect(buttons.some(t => t.includes("刷新"))).toBe(true);
  });

  it("P1-06 运维工具模板：页头标题与操作按钮可见", async () => {
    mockRoute.path = "/ops/tools";
    const wrapper = await mountPage(OpsToolsPage);
    await flushPromises();
    expect(wrapper.text()).toContain("运维工具模板");
    const buttons = wrapper.findAll("button").map(b => b.text());
    expect(buttons.some(t => t.includes("新建工具"))).toBe(true);
  });
});

describe("PKG-POLISH-1：表详情中文治理成果可视化", () => {
  it("P1-07 标题带中文表名、副标题优先业务描述", async () => {
    const wrapper = await mountTableDetail();
    expect(wrapper.text()).toContain("R1.VISITS（病案首页）");
    expect(wrapper.text()).toContain("住院病案首页主表，含离院方式与费用汇总");
  });

  it("P1-08 基本信息卡展示中文表名/业务描述/所属系统", async () => {
    const wrapper = await mountTableDetail();
    const text = wrapper.text();
    expect(text).toContain("中文表名");
    expect(text).toContain("病案首页");
    expect(text).toContain("业务描述");
    expect(text).toContain("所属系统");
    expect(text).toContain("DATA_CENTER");
  });

  it("P1-09 字段列表有【中文名称】列并渲染中文名", async () => {
    const wrapper = await mountTableDetail();
    const headers = wrapper.findAll(".el-table__header th").map(h => h.text());
    expect(headers.some(h => h.includes("中文名称"))).toBe(true);
    expect(wrapper.text()).toContain("患者编号");
    expect(wrapper.text()).toContain("离院方式");
  });

  it("P1-10 业务说明列综合展示 + 值域提示 + 敏感徽章", async () => {
    const wrapper = await mountTableDetail();
    const text = wrapper.text();
    // business_desc_cn 优先于 comment
    expect(text).toContain("全院唯一患者主索引");
    // comment 兜底（DISCHARGE_DISPOSITION 无 business_desc_cn）
    expect(text).toContain("离院方式");
    expect(text).toContain("值域");
    expect(text).toContain("敏感");
  });

  it("P1-11 本地搜索支持按中文名与业务说明过滤", async () => {
    const wrapper = await mountTableDetail();
    const vm = wrapper.vm as unknown as {
      colFilter: { keyword: string; nullable: string };
      filteredColumns: typeof COLUMNS_FIXTURE;
    };
    vm.colFilter.keyword = "患者编号";
    await flushPromises();
    expect(vm.filteredColumns.map(c => c.column_name)).toEqual(["PATIENT_ID"]);
    vm.colFilter.keyword = "主索引";
    await flushPromises();
    expect(vm.filteredColumns.map(c => c.column_name)).toEqual(["PATIENT_ID"]);
    vm.colFilter.keyword = "";
    await flushPromises();
    expect(vm.filteredColumns.length).toBe(2);
  });

  it("P1-12 编辑注释对话框预填 Schema 修复后的 business_desc_cn", async () => {
    const wrapper = await mountTableDetail();
    const vm = wrapper.vm as unknown as { openAnnotDialog: () => void; annotForm: { business_desc_cn: string } };
    vm.openAnnotDialog();
    await flushPromises();
    expect(vm.annotForm.business_desc_cn).toBe("住院病案首页主表，含离院方式与费用汇总");
  });
});

describe("PKG-POLISH-1：AI 伴随抽屉 Auto-Brief on Open", () => {
  function askResult() {
    return {
      engine_mode: "local_knowledge_engine",
      degrade_note: null,
      executed: false,
      data_access: "metadata_only",
      dialect: "oracle",
      answer_markdown: "### R1.VISITS 速览\n- 病案首页主表",
      matched_tables: [{ score: 6, full_name: "R1.VISITS", table_name_cn: "病案首页", reasons: ["表名命中"] }],
      join_paths: [],
      matched_columns: [],
      value_domains: [],
      recipes: [],
      join_sql_snippet: null,
      suggested_questions: [],
      pitfalls: [],
      context_table: "R1.VISITS",
      context_neighbors: [{ table: "R1.EXAM_MASTER" }]
    };
  }

  async function mountCopilot(props: Record<string, unknown> = {}) {
    mockAsset.askAsset.mockResolvedValue(ok(askResult()));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER", ...props },
      global: { plugins: [createPinia(), ElementPlus] }
    });
    await flushPromises();
    return wrapper;
  }

  it("P1-13 autoBriefOnContext：打开即预填起点表并自动触发速览问答", async () => {
    const wrapper = await mountCopilot({ contextTable: "R1.VISITS", autoBriefOnContext: true });
    const vm = wrapper.vm as unknown as { fromTable: string; question: string };
    expect(vm.fromTable).toBe("R1.VISITS");
    expect(vm.question).toContain("R1.VISITS");
    expect(vm.question).toContain("核心用途");
    expect(mockAsset.askAsset).toHaveBeenCalledTimes(1);
    expect(mockAsset.askAsset.mock.calls[0][0]).toMatchObject({ context_table: "R1.VISITS" });
    expect(wrapper.text()).toContain("问答焦点：R1.VISITS");
    expect(wrapper.text()).toContain("R1.EXAM_MASTER");
  });

  it("P1-14 未开启 autoBriefOnContext：不自动提问（保持旧行为）", async () => {
    const wrapper = await mountCopilot({ contextTable: "R1.VISITS" });
    const vm = wrapper.vm as unknown as { fromTable: string; question: string };
    expect(mockAsset.askAsset).not.toHaveBeenCalled();
    expect(vm.fromTable).toBe("");
    expect(vm.question).toBe("");
  });

  it("P1-15 表详情抽屉打开后传入焦点表并自动速览", async () => {
    const wrapper = await mountTableDetail();
    const vm = wrapper.vm as unknown as { aiDrawerOpen: boolean };
    vm.aiDrawerOpen = true;
    await flushPromises();
    const copilot = wrapper.findComponent(ReAiCopilotInline);
    expect(copilot.exists()).toBe(true);
    expect(copilot.props("contextTable")).toBe("R1.VISITS");
    expect(copilot.props("autoBriefOnContext")).toBe(true);
  });
});

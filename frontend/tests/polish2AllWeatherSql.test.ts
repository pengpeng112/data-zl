/**
 * PKG-POLISH-2：AI 写 SQL 全天候降级与可复用资产提示——前端行为测试。
 * 覆盖：降级开关默认开启与文案、allow_rule_fallback 随请求传递、开关关闭传 false、
 * 规则引擎模式提示条+徽标+完整闭环（编辑器/复检/存草稿）、院内模型模式不显示降级提示、
 * 关联标准资产提示卡渲染与一键跳转、认证查询卡副标题格式。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";
import ElementPlus from "element-plus";

const mockApi = vi.hoisted(() => ({
  generateAiSql: vi.fn(),
  getAiSqlHistory: vi.fn(),
  getSystemDialect: vi.fn(),
  getTables: vi.fn(),
  listSystems: vi.fn(),
  previewAiSqlContext: vi.fn(),
  proposeSql: vi.fn(),
  recommendAiSqlTables: vi.fn(),
  scanAiSqlRisk: vi.fn()
}));

const mockRouter = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("vue-router", () => ({
  useRouter: () => mockRouter,
  useRoute: () => ({ query: {} })
}));

vi.mock("@/api/asset", () => ({
  generateAiSql: mockApi.generateAiSql,
  getAiSqlHistory: mockApi.getAiSqlHistory,
  getSystemDialect: mockApi.getSystemDialect,
  getTables: mockApi.getTables,
  listSystems: mockApi.listSystems,
  previewAiSqlContext: mockApi.previewAiSqlContext,
  proposeSql: mockApi.proposeSql,
  recommendAiSqlTables: mockApi.recommendAiSqlTables,
  scanAiSqlRisk: mockApi.scanAiSqlRisk
}));

import AiSqlPage from "@/views/asset/ai-sql/index.vue";

function okResp(data: unknown) {
  return { data };
}

function genResult(overrides: Record<string, unknown> = {}) {
  return {
    sql: "SELECT t0.PATIENT_ID FROM R1.VISITS t0 WHERE ROWNUM <= 100;",
    risk: { blocked: false },
    risk_items: [],
    engine_mode: "hospital_llm",
    degrade_note: null,
    dialect: "oracle",
    dialect_origin: "data_source",
    executed: false as const,
    auto_selected_tables: [],
    selected_tables: ["R1.VISITS"],
    context_digest: { tables: 1, relations: 0, value_domains: 0, payload_bytes: 800, truncated: false },
    context_details: { relations_detail: [], value_domains_detail: [], tables_detail: [] },
    ...overrides
  };
}

function fallbackResult(overrides: Record<string, unknown> = {}) {
  return genResult({
    engine_mode: "deterministic_rule_fallback",
    degrade_note: "院内大模型当前未连接，已由本地元数据规则引擎按正式 JOIN 与方言规范生成可编辑只读 SQL 模板",
    rule_engine: { join_tables: [], projection_count: 4, domain_hints: [], big_table_bounds: [] },
    ...overrides
  });
}

async function mountPage() {
  const wrapper = mount(AiSqlPage, { global: { plugins: [ElementPlus, createPinia()] } });
  await flushPromises();
  return wrapper;
}

/** 直接调 vm.generate 前置条件：问题文本已填 */
async function runGenerate(wrapper: Awaited<ReturnType<typeof mountPage>>) {
  const vm = wrapper.vm as unknown as { question: string; generate: () => Promise<void> };
  vm.question = "按离院方式统计出院患者";
  await vm.generate();
  await flushPromises();
}

describe("PKG-POLISH-2 前端：全天候降级与可复用资产提示", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.listSystems.mockResolvedValue(okResp([{ system_code: "DATA_CENTER", system_name_cn: "数据中心" }]));
    mockApi.getSystemDialect.mockResolvedValue(okResp({ system_code: "DATA_CENTER", dialect: "oracle", dialect_origin: "default", sources: [], hint: null }));
    mockApi.getTables.mockResolvedValue(okResp({ items: [] }));
    mockApi.getAiSqlHistory.mockResolvedValue(okResp({ items: [] }));
  });

  it("P2F-01 降级开关默认开启且文案可见", async () => {
    const wrapper = await mountPage();
    const checkbox = wrapper.find(".fallback-check");
    expect(checkbox.exists()).toBe(true);
    expect(checkbox.text()).toContain("模型离线时自动降级本地规则模板");
    const vm = wrapper.vm as unknown as { allowRuleFallback: boolean };
    expect(vm.allowRuleFallback).toBe(true);
  });

  it("P2F-02 生成请求携带 allow_rule_fallback: true（默认开）", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(genResult()));
    const wrapper = await mountPage();
    await runGenerate(wrapper);
    expect(mockApi.generateAiSql).toHaveBeenCalledTimes(1);
    const payload = mockApi.generateAiSql.mock.calls[0][0];
    expect(payload.allow_rule_fallback).toBe(true);
  });

  it("P2F-03 关闭开关后请求传 false", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(genResult()));
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as { allowRuleFallback: boolean; question: string; generate: () => Promise<void> };
    vm.allowRuleFallback = false;
    vm.question = "按离院方式统计出院患者";
    await vm.generate();
    await flushPromises();
    expect(mockApi.generateAiSql.mock.calls[0][0].allow_rule_fallback).toBe(false);
  });

  it("P2F-04 规则引擎模式：降级提示条+徽标，编辑器与闭环按钮全部可用", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(fallbackResult()));
    const wrapper = await mountPage();
    await runGenerate(wrapper);
    const banner = wrapper.find(".fallback-banner");
    expect(banner.exists()).toBe(true);
    expect(banner.text()).toContain("本地规则引擎模板");
    expect(banner.text()).toContain("本地元数据规则引擎");
    const headerTags = wrapper.text();
    expect(headerTags).toContain("本地规则引擎");
    expect(wrapper.find(".sql-editor").exists()).toBe(true);
    const saveBtn = wrapper.findAll("button").find(b => b.text().includes("存为 AI 草稿"));
    expect(saveBtn).toBeTruthy();
    expect((saveBtn!.element as HTMLButtonElement).disabled).toBe(false);
    const copyBtn = wrapper.findAll("button").find(b => b.text().includes("复制 SQL"));
    expect((copyBtn!.element as HTMLButtonElement).disabled).toBe(false);
  });

  it("P2F-05 规则引擎模板可走完复检→存草稿闭环（拿到草稿号）", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(fallbackResult()));
    mockApi.scanAiSqlRisk.mockResolvedValue(okResp({ sql_length: 60, dialect: "oracle", risk_flags: {}, risk_items: [], safe_for_review: true }));
    mockApi.proposeSql.mockResolvedValue(okResp({ draft_id: 12, warning: "草稿已保存，需人工审核后执行" }));
    const wrapper = await mountPage();
    await runGenerate(wrapper);
    const vm = wrapper.vm as unknown as { recheck: () => Promise<void>; saveAsDraft: () => Promise<void> };
    await vm.recheck();
    await flushPromises();
    await vm.saveAsDraft();
    await flushPromises();
    expect(mockApi.scanAiSqlRisk).toHaveBeenCalledWith(expect.objectContaining({ dialect: "oracle" }));
    expect(mockApi.proposeSql).toHaveBeenCalledWith(expect.objectContaining({ sql_text: expect.stringContaining("SELECT") }));
  });

  it("P2F-06 院内模型正常模式：不显示降级提示条，标注院内模型", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(genResult()));
    const wrapper = await mountPage();
    await runGenerate(wrapper);
    expect(wrapper.find(".fallback-banner").exists()).toBe(false);
    expect(wrapper.text()).toContain("院内模型");
    expect(wrapper.text()).not.toContain("本地规则引擎模板");
  });

  it("P2F-07 命中关联标准资产：提示卡渲染并一键跳转对应页面", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(genResult({
      related_recipes: {
        relation_recipes: [{ kind: "relation_recipe", id: "RC_01", version: 1, title: "就诊检查关联视图", primary_tables: ["R1.VISITS", "R1.EXAM_MASTER"], join_count: 1, link: "/asset/relation-recipes" }],
        query_assets: [{ kind: "query_asset", query_code: "QRY_01", title: "住院离院方式月度统计", version: 2, dialect: "oracle", sql_available: "full_read_permission_required", link: "/asset/queries" }],
        sql_full_read: false
      }
    })));
    const wrapper = await mountPage();
    await runGenerate(wrapper);
    const hints = wrapper.find(".recipe-hints");
    expect(hints.exists()).toBe(true);
    expect(hints.text()).toContain("先复用现成认证口径");
    expect(hints.text()).toContain("住院离院方式月度统计");
    expect(hints.text()).toContain("就诊检查关联视图");
    const chips = wrapper.findAll(".recipe-chip");
    expect(chips.length).toBe(2);
    await chips[0].trigger("click");
    expect(mockRouter.push).toHaveBeenCalledWith("/asset/queries");
    await chips[1].trigger("click");
    expect(mockRouter.push).toHaveBeenCalledWith("/asset/relation-recipes");
  });

  it("P2F-08 认证查询卡副标题带编码/版本/方言，关系配方卡带表清单与 JOIN 数", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(genResult({
      related_recipes: {
        relation_recipes: [{ kind: "relation_recipe", id: "RC_01", title: "配方", primary_tables: ["R1.VISITS", "R1.EXAM_MASTER", "R1.OTHER", "R1.MORE"], join_count: 3, link: "/asset/relation-recipes" }],
        query_assets: [{ kind: "query_asset", query_code: "QRY_01", title: "查询", version: 2, dialect: "oracle", link: "/asset/queries" }],
        sql_full_read: false
      }
    })));
    const wrapper = await mountPage();
    await runGenerate(wrapper);
    const subs = wrapper.findAll(".recipe-sub").map(n => n.text());
    expect(subs.some(t => t.includes("编码 QRY_01") && t.includes("v2") && t.includes("oracle"))).toBe(true);
    expect(subs.some(t => t.includes("R1.VISITS、R1.EXAM_MASTER") && t.includes("3 组 JOIN"))).toBe(true);
  });
});

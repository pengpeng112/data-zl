/**
 * PKG-DAY3-PRO S4：Copilot 前端行为测试（≥8 项）。
 * 覆盖：双模式切换清理、提问渲染、降级提示、路径链含 candidate 警告、
 * Markdown 安全渲染、建议追问、带入 SQL、tab 四卡。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";
import ElementPlus from "element-plus";

const mockApi = vi.hoisted(() => ({
  askAsset: vi.fn(),
  generateAiSql: vi.fn(),
  recommendAiSqlTables: vi.fn(),
  previewAiSqlContext: vi.fn(),
  scanAiSqlRisk: vi.fn(),
  getAiSqlHistory: vi.fn(),
  getTables: vi.fn(),
  listSystems: vi.fn()
}));

const mockRouter = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("vue-router", () => ({
  useRouter: () => mockRouter,
  useRoute: () => ({ query: {} })
}));

vi.mock("@/api/asset", () => ({
  askAsset: mockApi.askAsset,
  generateAiSql: mockApi.generateAiSql,
  recommendAiSqlTables: mockApi.recommendAiSqlTables,
  previewAiSqlContext: mockApi.previewAiSqlContext,
  scanAiSqlRisk: mockApi.scanAiSqlRisk,
  getAiSqlHistory: mockApi.getAiSqlHistory,
  getTables: mockApi.getTables,
  listSystems: mockApi.listSystems
}));

import AiSqlPage from "@/views/asset/ai-sql/index.vue";
import ReAiCopilotInline from "@/views/asset/ai-sql/components/ReAiCopilotInline.vue";

function okResp(data: unknown) {
  return { data };
}

function askResult(overrides: Record<string, unknown> = {}) {
  return {
    engine_mode: "local_knowledge_engine",
    degrade_note: "模型未配置，已使用本地知识引擎回答",
    executed: false,
    data_access: "metadata_only",
    dialect: "oracle",
    answer_markdown: "### 问答（本地知识引擎）\n- `R1.VISITS`（病案首页）",
    matched_tables: [{ score: 6, full_name: "R1.VISITS", table_name_cn: "病案首页", reasons: ["表名命中"] }],
    join_paths: [{
      found: true, hops: 1, layer: "formal",
      paths: [[{
        from_table: "R1.VISITS", to_table: "R1.EXAM_MASTER",
        from_columns: ["EXAM_NO"], to_columns: ["EXAM_NO"],
        join_condition: "R1.VISITS.EXAM_NO = R1.EXAM_MASTER.EXAM_NO",
        cardinality: "1:N", relation_id: 7, edge_usable: true
      }]]
    }],
    matched_columns: [{ table: "R1.VISITS", column: "DISCHARGE_DISPOSITION", column_name_cn: "离院方式" }],
    value_domains: [{ schema_name: "R1", table_name: "VISITS", column_name: "DISCHARGE_DISPOSITION", code: "4", meaning: "非医嘱离院" }],
    recipes: [],
    join_sql_snippet: "FROM R1.VISITS t0\nLEFT JOIN R1.EXAM_MASTER t0_r ON R1.VISITS.EXAM_NO = R1.EXAM_MASTER.EXAM_NO",
    suggested_questions: ["R1.VISITS 有哪些字段？"],
    ...overrides
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockApi.getTables.mockResolvedValue(okResp({ items: [] }));
  mockApi.getAiSqlHistory.mockResolvedValue(okResp({ items: [] }));
  mockApi.listSystems.mockResolvedValue(okResp({ items: [{ system_code: "DATA_CENTER", system_name_cn: "数据中心" }] }));
});

async function mountPage() {
  const wrapper = mount(AiSqlPage, { global: { plugins: [ElementPlus, createPinia()] } });
  await flushPromises();
  return wrapper;
}

describe("Copilot Day3", () => {
  it("S4-1 双模式 segmented：copilot 模式隐藏 SQL 工作台并显示问答面板", async () => {
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as { mode: string };
    vm.mode = "copilot";
    await flushPromises();
    expect(wrapper.find(".workbench").exists()).toBe(false);
    expect(wrapper.findComponent({ name: "ReAiCopilotInline" }).exists()).toBe(true);
    vm.mode = "sql";
    await flushPromises();
    expect(wrapper.find(".workbench").exists()).toBe(true);
  });

  it("S4-2 提问渲染回答与降级提示（模型不可用）", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult()));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER" },
      global: { plugins: [ElementPlus, createPinia()] }
    });
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "离院方式用什么表";
    await vm.ask();
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("本地知识引擎");
    expect(text).toContain("病案首页");
    expect(mockApi.askAsset).toHaveBeenCalledWith(expect.objectContaining({ system_code: "DATA_CENTER" }));
  });

  it("S4-3 路径链渲染逐跳列与组合键", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult()));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER" },
      global: { plugins: [ElementPlus, createPinia()] }
    });
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void>; result: unknown; activeTab: string };
    vm.question = "两表怎么关联";
    await vm.ask();
    await flushPromises();
    expect(vm.result.join_paths[0].paths[0][0].from_columns).toEqual(["EXAM_NO"]);
    vm.activeTab = "paths";
    await flushPromises();
    expect(wrapper.text()).toContain("EXAM_NO");
    expect(wrapper.text()).toContain("R1.VISITS");
  });

  it("S4-4 candidate 路径显著警告", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult({
      join_paths: [{
        found: true, hops: 1, layer: "mixed",
        note: "路径含 candidate 边，不作为业务真值；SQL 生效需正式关系",
        paths: [[{ from_table: "R1.PATIENT", to_table: "R1.LAB", from_columns: ["PATIENT_ID"], to_columns: ["PATIENT_ID"], join_condition: "a=b", edge_usable: true }]]
      }]
    })));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER" },
      global: { plugins: [ElementPlus, createPinia()] }
    });
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "患者和检验怎么关联";
    await vm.ask();
    await flushPromises();
    expect(wrapper.text()).toContain("candidate");
    expect(wrapper.text()).toContain("不作业务真值");
  });

  it("S4-5 Markdown 安全渲染：HTML 被转义、无脚本", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult({
      answer_markdown: "测试 <img src=x onerror=alert(1)> 与 `code` 与 **粗体**"
    })));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER" },
      global: { plugins: [ElementPlus, createPinia()] }
    });
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "安全测试";
    await vm.ask();
    await flushPromises();
    expect(wrapper.find("img[src=x]").exists()).toBe(false);
    expect(wrapper.text()).toContain("<img src=x onerror=alert(1)>");
    expect(wrapper.findAll("code").length).toBeGreaterThan(0);
  });

  it("S4-6 建议追问点击即提问（ask 再次调用）", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult()));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER" },
      global: { plugins: [ElementPlus, createPinia()] }
    });
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "初始问题";
    await vm.ask();
    await flushPromises();
    const calls = mockApi.askAsset.mock.calls.length;
    // 建议追问标签文本在 DOM 中渲染（suggest_questions 来自响应）
    expect(wrapper.text()).toContain("R1.VISITS 有哪些字段？");
    const sugTag = wrapper.findAll(".el-tag").filter(t => t.text().includes("有哪些字段")).at(0);
    expect(sugTag).toBeTruthy();
    await sugTag!.trigger("click");
    await flushPromises();
    expect(mockApi.askAsset.mock.calls.length).toBeGreaterThan(calls);
  });

  it("S4-7 带入 SQL：emit bring-sql 且含骨架与表", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult()));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER" },
      global: { plugins: [ElementPlus, createPinia()] }
    });
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "关联";
    await vm.ask();
    await flushPromises();
    const btn = wrapper.findAll("button").find(b => b.text().includes("带入 SQL 编写"));
    expect(btn).toBeTruthy();
    await btn!.trigger("click");
    const evt = wrapper.emitted("bring-sql");
    expect(evt).toBeTruthy();
    expect((evt![0][0] as { sql: string }).sql).toContain("LEFT JOIN");
    expect((evt![0][0] as { tables: string[] }).tables).toContain("R1.VISITS");
  });

  it("S4-8 主页接收 bring-sql：切回 sql 模式、标脏、复检前禁送审", async () => {
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as {
      mode: string; onCopilotBringSql: (p: { sql: string; tables: string[] }) => void;
      selectedTables: string[]; sqlDirty: boolean; recheckResult: unknown;
    };
    vm.onCopilotBringSql({ sql: "FROM R1.VISITS t0\nLEFT JOIN R1.EXAM x ON 1=1", tables: ["R1.VISITS", "R1.EXAM_MASTER"] });
    expect(vm.mode).toBe("sql");
    expect(vm.selectedTables).toEqual(["R1.VISITS", "R1.EXAM_MASTER"]);
    expect(vm.sqlDirty).toBe(true);
    expect(vm.recheckResult).toBeNull();
  });

  it("S4-9 请求竞态：旧 ask 迟到响应不覆盖", async () => {
    let resolveOld!: (v: unknown) => void;
    mockApi.askAsset.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve; }));
    mockApi.askAsset.mockResolvedValueOnce(okResp(askResult({ answer_markdown: "新回答" })));
    const wrapper = mount(ReAiCopilotInline, {
      props: { systemCode: "DATA_CENTER" },
      global: { plugins: [ElementPlus, createPinia()] }
    });
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "第一问";
    const p1 = vm.ask();
    vm.question = "第二问";
    const p2 = vm.ask();
    resolveOld(okResp(askResult({ answer_markdown: "旧回答" })));
    await Promise.all([p1, p2]);
    await flushPromises();
    expect((wrapper.vm as unknown as { result: { answer_markdown: string } }).result.answer_markdown).toBe("新回答");
  });
});

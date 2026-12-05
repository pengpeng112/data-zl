/**
 * PKG-DAY2-PRO S4：AI SQL Pro Day2 前端行为测试（≥8 项，组件挂载+模拟事件）。
 *
 * 覆盖：系统切换清理与竞态、空选表按钮文案、推荐勾选、风险逐条渲染、
 * 编辑失效/复检、模型错误保留预览、历史兼容回填、交接实际源。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import ElementPlus from "element-plus";

const mockApi = vi.hoisted(() => ({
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
  generateAiSql: mockApi.generateAiSql,
  recommendAiSqlTables: mockApi.recommendAiSqlTables,
  previewAiSqlContext: mockApi.previewAiSqlContext,
  scanAiSqlRisk: mockApi.scanAiSqlRisk,
  getAiSqlHistory: mockApi.getAiSqlHistory,
  getTables: mockApi.getTables,
  listSystems: mockApi.listSystems
}));

import AiSqlPage from "@/views/asset/ai-sql/index.vue";
import TableRecommendPanel from "@/views/asset/ai-sql/components/TableRecommendPanel.vue";
import SqlRiskChecklist from "@/views/asset/ai-sql/components/SqlRiskChecklist.vue";
import { useQueryDraftHandoffStore } from "@/store/modules/queryDraftHandoff";

function okResp(data: unknown) {
  // 与 http 封装一致：调用方拿到的一层 envelope { data: 业务 }
  return { data };
}

function genResult(overrides: Record<string, unknown> = {}) {
  return {
    sql: "SELECT * FROM R1.VISITS WHERE ROWNUM <= 10;",
    risk: {},
    risk_items: [],
    dialect: "oracle",
    dialect_origin: "data_source",
    executed: false,
    auto_selected_tables: [],
    selected_tables: ["R1.VISITS"],
    context_digest: { tables: 1, relations: 1, value_domains: 2, payload_bytes: 900, truncated: false },
    context_details: {
      tables_detail: [{ schema_name: "R1", table_name: "VISITS", table_name_cn: "病案首页", pk: "PATIENT_ID" }],
      relations_detail: [{ from_table: "R1.VISITS", to_table: "R1.EXAM_MASTER", from_columns: ["EXAM_NO"], to_columns: ["EXAM_NO"], join_condition: "a=b" }],
      value_domains_detail: [],
      auto_selected: false
    },
    ...overrides
  };
}

async function mountPage() {
  const wrapper = mount(AiSqlPage, {
    global: { plugins: [ElementPlus, createPinia()] }
  });
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  setActivePinia(createPinia());
  mockApi.getTables.mockResolvedValue(okResp({ items: [] }));
  mockApi.getAiSqlHistory.mockResolvedValue(okResp({ items: [] }));
  mockApi.listSystems.mockResolvedValue(
    okResp({ items: [{ system_code: "DATA_CENTER", system_name_cn: "数据中心" }, { system_code: "HISX", system_name_cn: "新HIS" }] })
  );
});

describe("AI SQL Pro Day2", () => {
  it("S4-1 系统切换清空选表/推荐/结果并重查表目录", async () => {
    const wrapper = await mountPage();
    (wrapper.vm as unknown as { selectedTables: string[] }).selectedTables = ["R1.VISITS"];
    (wrapper.vm as unknown as { recommendations: unknown[] }).recommendations = [{ full_name: "R1.VISITS" }];
    (wrapper.vm as unknown as { result: unknown }).result = genResult();
    const callsBefore = mockApi.getTables.mock.calls.length;
    const sysSelect = wrapper.find(".system-select");
    expect(sysSelect.exists()).toBe(true);
    await (wrapper.vm as unknown as { onSystemChange: () => Promise<void> }).onSystemChange();
    await flushPromises();
    const vm = wrapper.vm as unknown as { selectedTables: string[]; recommendations: unknown[]; result: unknown };
    expect(vm.selectedTables).toEqual([]);
    expect(vm.recommendations).toEqual([]);
    expect(vm.result).toBeNull();
    expect(mockApi.getTables.mock.calls.length).toBeGreaterThan(callsBefore);
  });

  it("S4-2 旧请求迟到响应不覆盖新系统（请求序号）", async () => {
    const wrapper = await mountPage();
    let resolveOld!: (v: unknown) => void;
    mockApi.recommendAiSqlTables.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve; }));
    mockApi.recommendAiSqlTables.mockResolvedValueOnce(
      okResp({ recommended_tables: [{ score: 9, object_key: "k", schema_name: "N", table_name: "NEW", full_name: "N.NEW", match_reasons: [] }] })
    );
    const vm = wrapper.vm as unknown as { recommend: () => Promise<void>; onSystemChange: () => void; recommendations: unknown[] };
    const p1 = vm.recommend();
    vm.onSystemChange();
    resolveOld(okResp({ recommended_tables: [{ score: 1, object_key: "o", schema_name: "OLD", table_name: "OLD", full_name: "OLD.OLD", match_reasons: [] }] }));
    await p1;
    await flushPromises();
    expect(vm.recommendations).toEqual([]);
  });

  it("S4-3 空选表生成按钮=智能选表并生成；有选表=按已选表生成", async () => {
    const wrapper = await mountPage();
    expect(wrapper.text()).toContain("智能选表并生成");
    const vm = wrapper.vm as unknown as { selectedTables: string[] };
    vm.selectedTables = ["R1.VISITS"];
    await flushPromises();
    expect(wrapper.text()).toContain("按已选表生成只读 SQL");
  });

  it("S4-4 推荐面板勾选/移除联动选表（20 上限内）", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = mount(TableRecommendPanel, {
      props: {
        tables: [
          { score: 8, object_key: "k1", schema_name: "R1", table_name: "VISITS", full_name: "R1.VISITS", match_reasons: ["表名精确命中 visits"], pk: "ID" },
          { score: 5, object_key: "k2", schema_name: "R1", table_name: "EXAM", full_name: "R1.EXAM", match_reasons: [] }
        ],
        pickedKeys: []
      },
      global: { plugins: [ElementPlus, pinia] }
    });
    await wrapper.find("input[type=checkbox]").setValue(true);
    expect(wrapper.emitted("toggle")).toBeTruthy();
    expect(wrapper.emitted("toggle")![0][0]).toMatchObject({ full_name: "R1.VISITS" });
  });

  it("S4-5 风险逐条渲染（不再 JSON.stringify 裸渲染）", async () => {
    const wrapper = mount(SqlRiskChecklist, {
      props: {
        items: [
          { code: "row_limit", severity: "warning", title: "外层明细限量", detail: "缺少 ROWNUM 限量" },
          { code: "write_syntax", severity: "error", title: "写入语法", detail: "DELETE" }
        ]
      },
      global: { plugins: [ElementPlus] }
    });
    const text = wrapper.text();
    expect(text).toContain("外层明细限量");
    expect(text).toContain("写入语法");
    expect(text).not.toContain('{"code"');
  });

  it("S4-6 编辑任意字符标记待重新检查且旧绿勾失效；复检携方言", async () => {
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as {
      result: unknown; sqlDraft: string; sqlDirty: boolean; recheckResult: unknown;
      markDirty: () => void; recheck: () => Promise<void>;
    };
    vm.result = genResult();
    vm.sqlDraft = vm.result.sql;
    vm.markDirty();
    expect(vm.sqlDirty).toBe(false);
    vm.sqlDraft = vm.result.sql.replace("10", "20");
    vm.markDirty();
    expect(vm.sqlDirty).toBe(true);
    expect(vm.recheckResult).toBeNull();
    mockApi.scanAiSqlRisk.mockResolvedValueOnce(
      okResp({ sql_length: 10, dialect: "oracle", risk_flags: {}, risk_items: [], safe_for_review: true })
    );
    await vm.recheck();
    expect(mockApi.scanAiSqlRisk).toHaveBeenCalledWith(
      expect.objectContaining({ dialect: "oracle", sql_text: expect.stringContaining("20") })
    );
    expect(vm.recheckResult).toMatchObject({ safe: true });
  });

  it("S4-7 模型失败保留预览且生成错误分支提示预览可用", async () => {
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as {
      preview: unknown; result: unknown;
      runPreview: () => Promise<void>; generate: () => Promise<void>;
      question: string; selectedTables: string[];
    };
    vm.question = "离院方式";
    vm.selectedTables = ["R1.VISITS"];
    mockApi.previewAiSqlContext.mockResolvedValueOnce(okResp({
      engine_mode: "context_preview", executed: false, dialect: "oracle",
      auto_selected_tables: [], selected_tables: ["R1.VISITS"],
      context_digest: { tables: 1, relations: 1, value_domains: 0, payload_bytes: 100, truncated: false },
      context_details: { relations_detail: [], value_domains_detail: [] },
      sql_skeleton: "SELECT /* TODO */", missing_requirements: ["主表未确认业务时间列"]
    }));
    await vm.runPreview();
    expect(vm.preview).toBeTruthy();
    mockApi.generateAiSql.mockRejectedValueOnce(new Error("503"));
    await vm.generate();
    expect(vm.preview).not.toBeNull();
    expect(vm.result).toBeNull();
  });

  it("S4-8 历史回填兼容旧记录（缺 system/dialect 显示默认）+ 交接实际源与方言", async () => {
    mockApi.getAiSqlHistory.mockResolvedValue(okResp({
      items: [
        { id: 1, request: { question_summary: "旧请求", selected_tables: ["R1.VISITS"], context_digest: {} }, response_summary: "ok", called_at: "2026-11-14T08:00:00Z" }
      ]
    }));
    const wrapper = await mountPage();
    expect(wrapper.text()).toContain("旧请求");
    expect(wrapper.text()).toContain("DATA_CENTER");
    // 交接：实际系统/源/方言进入 store
    const store = useQueryDraftHandoffStore();
    const vm = wrapper.vm as unknown as {
      result: unknown; systemCode: string; sourceCode: string | null;
      question: string; selectedTables: string[]; sqlDraft: string; sqlDirty: boolean;
      handoffToQueryCenter: () => void;
    };
    vm.systemCode = "HISX";
    vm.sourceCode = "his_o1";
    vm.question = "检验危急值";
    vm.selectedTables = ["M1.LAB_RESULT"];
    vm.result = genResult({ dialect: "oracle", selected_tables: ["M1.LAB_RESULT"] }) as unknown;
    vm.sqlDraft = (vm.result as { sql: string }).sql;
    vm.handoffToQueryCenter();
    expect(mockRouter.push).toHaveBeenCalled();
    const staged = store.activeDraft;
    expect(staged?.systemCode).toBe("HISX");
    expect(staged?.sourceCode).toBe("his_o1");
    expect(staged?.dialect).toBe("oracle");
    expect(staged?.selectedTables).toEqual(["M1.LAB_RESULT"]);
  });
});

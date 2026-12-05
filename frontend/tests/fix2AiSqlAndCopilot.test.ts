/**
 * PKG-FIX-2 F2-S3：AI 写 SQL 与资产问答助手深度补完——前端行为测试（≥10 项）。
 * 覆盖：双表寻径器门禁与 get_path 调用、寻径结果/未命中告警、include_candidate 传递、
 * 避坑 Tab 橙色徽标与依据、命中表跳表详情、context_table 焦点传递、方言徽标即时显示、
 * 生成态 SqlContextInspector 持续可见、存草稿门禁、历史回填、跨页带参、listSystems 数组响应修复。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";
import ElementPlus from "element-plus";
import { readFileSync } from "node:fs";

const mockApi = vi.hoisted(() => ({
  askAsset: vi.fn(),
  dispatchAiTool: vi.fn(),
  getSystemDialect: vi.fn(),
  getTables: vi.fn(),
  listSystems: vi.fn(),
  generateAiSql: vi.fn(),
  recommendAiSqlTables: vi.fn(),
  previewAiSqlContext: vi.fn(),
  scanAiSqlRisk: vi.fn(),
  getAiSqlHistory: vi.fn(),
  proposeSql: vi.fn()
}));

const mockRouter = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("vue-router", () => ({
  useRouter: () => mockRouter,
  useRoute: () => ({ query: { mode: "copilot", system: "HIS_SOURCE", table: "HIS.PAT_VISIT" } })
}));

vi.mock("@/api/asset", () => ({
  askAsset: mockApi.askAsset,
  dispatchAiTool: mockApi.dispatchAiTool,
  getSystemDialect: mockApi.getSystemDialect,
  getTables: mockApi.getTables,
  listSystems: mockApi.listSystems,
  generateAiSql: mockApi.generateAiSql,
  recommendAiSqlTables: mockApi.recommendAiSqlTables,
  previewAiSqlContext: mockApi.previewAiSqlContext,
  scanAiSqlRisk: mockApi.scanAiSqlRisk,
  getAiSqlHistory: mockApi.getAiSqlHistory,
  proposeSql: mockApi.proposeSql
}));

import AiSqlPage from "@/views/asset/ai-sql/index.vue";
import ReAiCopilotInline from "@/views/asset/ai-sql/components/ReAiCopilotInline.vue";

function okResp(data: unknown) {
  return { data };
}

function askResult(overrides: Record<string, unknown> = {}) {
  return {
    engine_mode: "local_knowledge_engine",
    degrade_note: null,
    executed: false,
    data_access: "metadata_only",
    dialect: "oracle",
    answer_markdown: "### 问答（本地知识引擎）\n- `R1.VISITS`（病案首页）",
    matched_tables: [{ score: 6, full_name: "R1.VISITS", table_name_cn: "病案首页", reasons: ["表名命中"] }],
    join_paths: [],
    matched_columns: [],
    value_domains: [],
    recipes: [],
    join_sql_snippet: null,
    suggested_questions: [],
    pitfalls: [],
    context_table: null,
    context_neighbors: [],
    ...overrides
  };
}

function pathFound(hops: number) {
  const hop = (fromTable: string, toTable: string) => ({
    from_table: fromTable, to_table: toTable,
    from_columns: ["EXAM_NO"], to_columns: ["EXAM_NO"],
    join_condition: `${fromTable}.EXAM_NO = ${toTable}.EXAM_NO`,
    cardinality: "1:N", relation_id: 7, edge_usable: true
  });
  const path = [] as ReturnType<typeof hop>[];
  const tables = ["R1.VISITS", "R1.EXAM_MASTER", "R2.EXAM_REPORT"];
  for (let i = 0; i < hops; i += 1) path.push(hop(tables[i], tables[i + 1]));
  return { found: true, paths: [path], hops, path_count: 1, layer: "formal", note: `已找到 1 条等长最短路径` };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockApi.getTables.mockResolvedValue(okResp({ items: [] }));
  mockApi.getAiSqlHistory.mockResolvedValue(okResp({ items: [] }));
  mockApi.listSystems.mockResolvedValue(okResp([{ system_code: "DATA_CENTER", system_name_cn: "数据中心" }]));
  mockApi.getSystemDialect.mockResolvedValue(okResp({ system_code: "DATA_CENTER", dialect: "oracle", dialect_origin: "default", sources: [], hint: null }));
  mockApi.dispatchAiTool.mockResolvedValue(okResp({ tool_name: "get_path", executed: false, status: "success", data_access: "metadata_only", result: { found: false, paths: [], hops: 0, path_count: 0, layer: null, note: null } }));
});

async function mountInline(props: Record<string, unknown> = {}) {
  const wrapper = mount(ReAiCopilotInline, {
    props: { systemCode: "DATA_CENTER", ...props },
    global: { plugins: [ElementPlus, createPinia()] }
  });
  await flushPromises();
  return wrapper;
}

async function mountPage() {
  const wrapper = mount(AiSqlPage, { global: { plugins: [ElementPlus, createPinia()] } });
  await flushPromises();
  return wrapper;
}

describe("PKG-FIX-2 前端：Copilot 双表寻径器", () => {
  it("F2-01 寻径器工具条渲染；起终点未选齐时查找按钮禁用", async () => {
    const wrapper = await mountInline();
    expect(wrapper.find(".pathfinder").exists()).toBe(true);
    const findBtn = wrapper.findAll("button").find(b => b.text().includes("查找最短路径"));
    expect(findBtn).toBeTruthy();
    const vm = wrapper.vm as unknown as { fromTable: string; toTable: string };
    expect((findBtn!.element as HTMLButtonElement).disabled).toBe(true);
    vm.fromTable = "R1.VISITS";
    await flushPromises();
    expect((findBtn!.element as HTMLButtonElement).disabled).toBe(true);
    vm.toTable = "R2.EXAM_REPORT";
    await flushPromises();
    expect((findBtn!.element as HTMLButtonElement).disabled).toBe(false);
  });

  it("F2-02 查找最短路径：走只读 get_path 工具分发并渲染 2 跳链", async () => {
    mockApi.dispatchAiTool.mockResolvedValue(okResp({
      tool_name: "get_path", executed: false, status: "success", data_access: "metadata_only",
      result: pathFound(2)
    }));
    const wrapper = await mountInline();
    const vm = wrapper.vm as unknown as { fromTable: string; toTable: string; findPath: () => Promise<void> };
    vm.fromTable = "R1.VISITS";
    vm.toTable = "R2.EXAM_REPORT";
    await vm.findPath();
    await flushPromises();
    expect(mockApi.dispatchAiTool).toHaveBeenCalledWith({
      tool_name: "get_path",
      params: { from_table: "R1.VISITS", to_table: "R2.EXAM_REPORT", include_candidate: false, system_code: "DATA_CENTER" }
    });
    const text = wrapper.find(".pathfinder").text();
    expect(text).toContain("最短 2 跳");
    expect(text).toContain("R1.VISITS");
    expect(text).toContain("R1.EXAM_MASTER");
    expect(text).toContain("R2.EXAM_REPORT");
  });

  it("F2-03 未找到路径：显式告警并提示含 candidate 重试", async () => {
    const wrapper = await mountInline();
    const vm = wrapper.vm as unknown as { fromTable: string; toTable: string; findPath: () => Promise<void> };
    vm.fromTable = "R1.VISITS";
    vm.toTable = "R3.ISL_B";
    await vm.findPath();
    await flushPromises();
    const text = wrapper.find(".pathfinder").text();
    expect(text).toContain("未找到正式关联路径");
    expect(text).toContain("含 candidate");
  });

  it("F2-04 include_candidate 开关：参数透传且告警不再声称正式", async () => {
    const wrapper = await mountInline();
    const vm = wrapper.vm as unknown as { fromTable: string; toTable: string; includeCandidate: boolean; findPath: () => Promise<void> };
    vm.fromTable = "R1.VISITS";
    vm.toTable = "R3.ISL_B";
    vm.includeCandidate = true;
    await vm.findPath();
    await flushPromises();
    expect(mockApi.dispatchAiTool.mock.calls[0][0].params.include_candidate).toBe(true);
    const text = wrapper.find(".pathfinder").text();
    expect(text).toContain("未找到关联路径");
    expect(text).not.toContain("未找到正式关联路径");
  });
});

describe("PKG-FIX-2 前端：避坑 Tab 与表详情跳转", () => {
  it("F2-05 本院避坑提示 Tab：橙色计数徽标 + 详情 + 依据可追溯", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult({
      pitfalls: [{ title: "EXAM_REPORT 无 PATIENT_ID", detail: "检查报告须经 EXAM_NO 关联 EXAM_MASTER 取患者信息。", matched_by: ["问题含检查报告"] }]
    })));
    const wrapper = await mountInline();
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void>; activeTab: string };
    vm.question = "检查报告里离院方式";
    await vm.ask();
    await flushPromises();
    const tabText = wrapper.find(".el-tabs__nav").text();
    expect(tabText).toContain("本院避坑提示");
    expect(tabText).toContain("1");
    vm.activeTab = "pitfalls";
    await flushPromises();
    const pane = wrapper.text();
    expect(pane).toContain("EXAM_REPORT 无 PATIENT_ID");
    expect(pane).toContain("须经 EXAM_NO 关联");
    expect(pane).toContain("依据：问题含检查报告");
  });

  it("F2-06 命中表行【查看表详情】跳 /asset/tables/:schema/:table", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult()));
    const wrapper = await mountInline();
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "病案首页";
    await vm.ask();
    await flushPromises();
    const btn = wrapper.findAll("button").find(b => b.text().includes("查看表详情"));
    expect(btn).toBeTruthy();
    await btn!.trigger("click");
    expect(mockRouter.push).toHaveBeenCalledWith("/asset/tables/R1/VISITS");
  });
});

describe("PKG-FIX-2 前端：上下文焦点与方言徽标", () => {
  it("F2-07 context_table：抽屉焦点标签随问传递，回答区显示焦点与直接关联", async () => {
    mockApi.askAsset.mockResolvedValue(okResp(askResult({
      context_table: "HIS.PAT_VISIT",
      context_neighbors: [{ table: "HIS.PAT_MASTER_INDEX", join_condition: "PATIENT_ID = PATIENT_ID", from_columns: ["PATIENT_ID"], to_columns: ["PATIENT_ID"], relation_id: 1 }]
    })));
    const wrapper = await mountInline({ contextTable: "HIS.PAT_VISIT" });
    expect(wrapper.find(".ctx-tag").text()).toContain("问答焦点：HIS.PAT_VISIT");
    const vm = wrapper.vm as unknown as { question: string; ask: () => Promise<void> };
    vm.question = "这张表怎么关联患者主索引";
    await vm.ask();
    await flushPromises();
    expect(mockApi.askAsset).toHaveBeenCalledWith(expect.objectContaining({ context_table: "HIS.PAT_VISIT" }));
    expect(wrapper.find(".ctx-line").text()).toContain("HIS.PAT_MASTER_INDEX");
  });

  it("F2-08 方言徽标即时显示；多源歧义时显示待定不猜方言", async () => {
    const wrapper = await mountInline();
    expect(wrapper.find(".dialect-badge").text()).toContain("Oracle");
    mockApi.getSystemDialect.mockResolvedValue(okResp({
      system_code: "F2X", dialect: null, dialect_origin: "ambiguous",
      sources: [{ source_code: "f2a", db_type: "oracle" }, { source_code: "f2b", db_type: "postgres" }],
      hint: "同系统多源方言不一致，需指定 source_code"
    }));
    const wrapper2 = await mountInline({ systemCode: "F2X" });
    expect(wrapper2.find(".dialect-badge").text()).toContain("方言待定");
  });
});

describe("PKG-FIX-2 前端：AI SQL 页生成态与存草稿", () => {
  function genResult(overrides: Record<string, unknown> = {}) {
    return {
      sql: "SELECT t0.* FROM R1.VISITS t0 WHERE ROWNUM <= 200",
      risk: { blocked: false },
      risk_items: [],
      dialect: "oracle",
      dialect_origin: "default",
      executed: false,
      auto_selected_tables: ["R1.VISITS"],
      selected_tables: ["R1.VISITS"],
      context_digest: { tables: 2, relations: 1, value_domains: 1, payload_bytes: 2048, truncated: false },
      context_details: {
        tables_detail: [{ schema_name: "R1", table_name: "VISITS", table_name_cn: "病案首页", columns: ["PATIENT_ID", "VISIT_ID"] }],
        relations_detail: [{ from_table: "R1.VISITS", to_table: "R1.EXAM_MASTER", from_columns: ["EXAM_NO"], to_columns: ["EXAM_NO"], join_condition: "R1.VISITS.EXAM_NO = R1.EXAM_MASTER.EXAM_NO", cardinality: "1:N" }],
        value_domains_detail: [{ schema_name: "R1", table_name: "VISITS", column_name: "DISCHARGE_DISPOSITION", code: "4", meaning: "非医嘱离院", status: "confirmed", version_no: 1 }],
        auto_selected: true,
        selected_tables: ["R1.VISITS"]
      },
      ...overrides
    };
  }

  it("F2-09 生成后 SqlContextInspector 持续可见并绑定生成上下文", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(genResult()));
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as { mode: string; question: string; generate: () => Promise<void>; result: unknown };
    vm.mode = "sql";
    vm.question = "按月统计住院人次";
    await vm.generate();
    await flushPromises();
    expect(vm.result).toBeTruthy();
    const inspector = wrapper.findComponent({ name: "SqlContextInspector" });
    expect(inspector.exists()).toBe(true);
    expect((inspector.props("relations") as unknown[]).length).toBe(1);
    expect(wrapper.text()).toContain("R1.VISITS");
    expect(wrapper.text()).toContain("R1.EXAM_MASTER");
  });

  it("F2-10 存为 AI 草稿：脏 SQL 禁用；干净 SQL 调 proposeSql 落草稿", async () => {
    mockApi.generateAiSql.mockResolvedValue(okResp(genResult()));
    mockApi.proposeSql.mockResolvedValue(okResp({ draft_id: 42, title: "按月统计住院人次", risk_flags: {}, value_domains: [], warning: "草稿已保存，需人工审核后执行" }));
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as { mode: string; question: string; generate: () => Promise<void>; sqlDirty: boolean; saveAsDraft: () => Promise<void> };
    vm.mode = "sql";
    vm.question = "按月统计住院人次";
    await vm.generate();
    await flushPromises();
    const findBtn = () => wrapper.findAll("button").find(b => b.text().includes("存为 AI 草稿"));
    expect(findBtn()).toBeTruthy();
    vm.sqlDirty = true;
    await flushPromises();
    expect((findBtn()!.element as HTMLButtonElement).disabled).toBe(true);
    vm.sqlDirty = false;
    await flushPromises();
    expect((findBtn()!.element as HTMLButtonElement).disabled).toBe(false);
    await vm.saveAsDraft();
    await flushPromises();
    expect(mockApi.proposeSql).toHaveBeenCalledTimes(1);
    expect(mockApi.proposeSql.mock.calls[0][0].sql_text).toContain("ROWNUM <= 200");
  });

  it("F2-11 历史回填重用：需求/选表/系统带回面板并切 SQL 模式", async () => {
    mockApi.getAiSqlHistory.mockResolvedValue(okResp({
      items: [{
        id: 9,
        request: { question_summary: "离院方式分布", selected_tables: ["R1.VISITS", "R1.EXAM_MASTER"], system_code: "F2X", source_code: null, dialect: "oracle", auto_selected: false },
        response_summary: "生成完成", called_at: "2026-11-18T10:00:00"
      }]
    }));
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as {
      mode: string; question: string; selectedTables: string[]; systemCode: string;
      history: { request: { question_summary: string; selected_tables: string[]; system_code: string } }[];
      reuseHistory: (row: { request: { question_summary: string; selected_tables: string[]; system_code: string } }) => void;
    };
    vm.mode = "sql";
    expect(vm.history.length).toBe(1);
    vm.reuseHistory(vm.history[0]);
    await flushPromises();
    expect(vm.question).toBe("离院方式分布");
    expect(vm.selectedTables).toEqual(["R1.VISITS", "R1.EXAM_MASTER"]);
    expect(vm.systemCode).toBe("F2X");
    expect(vm.mode).toBe("sql");
  });
});

describe("PKG-FIX-2 前端：跨页唤起与系统列表修复", () => {
  it("F2-12 跨页带参：?system 与 ?table 生效并传给 Copilot 焦点", async () => {
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as { systemCode: string; mode: string; copilotContextTable: string };
    expect(vm.mode).toBe("copilot");
    expect(vm.systemCode).toBe("HIS_SOURCE");
    expect(vm.copilotContextTable).toBe("HIS.PAT_VISIT");
    const inline = wrapper.findComponent({ name: "ReAiCopilotInline" });
    expect(inline.exists()).toBe(true);
    expect(inline.props("contextTable")).toBe("HIS.PAT_VISIT");
  });

  it("F2-13 listSystems 响应为数组：系统下拉不再恒空", async () => {
    mockApi.listSystems.mockResolvedValue(okResp([
      { system_code: "DATA_CENTER", system_name_cn: "数据中心" },
      { system_code: "F2X", system_name_cn: "双源系统" }
    ]));
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as { systems: { system_code: string }[] };
    expect(vm.systems.length).toBe(2);
    expect(vm.systems.map(s => s.system_code)).toEqual(["DATA_CENTER", "F2X"]);
  });

  it("F2-14 顶栏方言即时显示：切系统即查；歧义时展示提示不猜", async () => {
    mockApi.getSystemDialect.mockResolvedValue(okResp({ system_code: "F2P", dialect: "postgres", dialect_origin: "data_source:f2b", sources: [], hint: null }));
    const wrapper = await mountPage();
    const vm = wrapper.vm as unknown as { systemCode: string; loadDialect: () => Promise<void> };
    vm.systemCode = "F2P";
    await vm.loadDialect();
    await flushPromises();
    expect(wrapper.find(".safety-banner").text()).toContain("PostgreSQL/Vastbase");
    mockApi.getSystemDialect.mockResolvedValue(okResp({ system_code: "F2X", dialect: null, dialect_origin: "ambiguous", sources: [], hint: "同系统多源方言不一致，需指定 source_code" }));
    await vm.loadDialect();
    await flushPromises();
    expect(wrapper.find(".safety-banner").text()).toContain("方言待定：同系统多源方言不一致，需指定 source_code");
  });

  it("F2-15 三个跨页入口源码含 AI 唤起按钮与 ai.context.read 权限位", () => {
    const tablesSrc = readFileSync("src/views/asset/tables/index.vue", "utf-8");
    expect(tablesSrc).toContain("AI 问口径");
    expect(tablesSrc).toContain("ai.context.read");
    expect(tablesSrc).toContain("/asset/ai-sql");
    const graphSrc = readFileSync("src/views/asset/graph/index.vue", "utf-8");
    expect(graphSrc).toContain("AI 问口径");
    expect(graphSrc).toContain("ai.context.read");
    const detailSrc = readFileSync("src/views/asset/table-detail/index.vue", "utf-8");
    expect(detailSrc).toContain("AI 寻径 / 问口径");
    expect(detailSrc).toContain("ai.context.read");
    expect(detailSrc).toContain("ReAiCopilotInline");
  });
});

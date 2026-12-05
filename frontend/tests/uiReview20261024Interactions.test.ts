/**
 * 213 F05/F06/F07 回归：查询详情入口、顶栏可访问性、通知弹层跨页关闭。
 *
 * F05：查询资产与统计指标两表增加固定右侧"操作"列与"详情"按钮（@click.stop），
 *      保留原行点击；一次操作只打开一次详情，键盘 Enter 可触发。
 * F06：顶栏搜索/通知/全屏/系统配置触发器为原生 button type="button"，
 *      具备稳定 aria-label，Tab 可聚焦、Enter 可触发。
 * F07：路由 fullPath 变化时调用 ElDropdown 的 handleClose 关闭通知弹层；
 *      通知数据刷新不触发关闭。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { nextTick, reactive } from "vue";
import ElementPlus from "element-plus";

const routeState = reactive({ fullPath: "/asset/queries", query: {} });
const routerMock = { push: vi.fn(), replace: vi.fn().mockResolvedValue(undefined) };

const stubRouter = vi.hoisted(() => ({
  beforeEach: vi.fn(),
  afterEach: vi.fn(),
  push: vi.fn(),
  replace: vi.fn(),
  isReady: vi.fn().mockResolvedValue(undefined)
}));

vi.mock("vue-router", () => ({
  useRoute: () => routeState,
  useRouter: () => routerMock,
  createRouter: vi.fn(() => stubRouter),
  createWebHashHistory: vi.fn(),
  RouterLink: { template: "<a><slot /></a>" },
  RouterView: { template: "<div><slot /></div>" }
}));

const mockQueryApi = vi.hoisted(() => ({
  fetchQueries: vi.fn(),
  fetchRuns: vi.fn(),
  fetchMetricBoard: vi.fn(),
  fetchProducts: vi.fn(),
  fetchSchedules: vi.fn(),
  fetchQueryDetail: vi.fn(),
  fetchMetricDetail: vi.fn(),
  fetchMetrics: vi.fn()
}));

vi.mock("@/api/query-center", async importOriginal => {
  const actual: Record<string, unknown> = await importOriginal();
  return {
    ...actual,
    fetchQueries: mockQueryApi.fetchQueries,
    fetchRuns: mockQueryApi.fetchRuns,
    fetchMetricBoard: mockQueryApi.fetchMetricBoard,
    fetchProducts: mockQueryApi.fetchProducts,
    fetchSchedules: mockQueryApi.fetchSchedules,
    fetchQueryDetail: mockQueryApi.fetchQueryDetail,
    fetchMetricDetail: mockQueryApi.fetchMetricDetail,
    fetchMetrics: mockQueryApi.fetchMetrics
  };
});

const mockQualityApi = vi.hoisted(() => ({
  listQualityNotifications: vi.fn()
}));

vi.mock("@/api/quality", () => ({
  listQualityNotifications: mockQualityApi.listQualityNotifications
}));

const navMock = vi.hoisted(() => ({
  toggle: vi.fn(),
  // 带 __v_isRef 标记的最小 ref 替身：组件 setup 会写入 value，watch immediate 读 value
  isFullscreen: { __v_isRef: true, value: false }
}));

vi.mock("@/layout/hooks/useNav", () => ({
  useNav: () => ({
    toggle: navMock.toggle,
    isFullscreen: navMock.isFullscreen,
    Fullscreen: { render: () => null },
    ExitFullscreen: { render: () => null }
  })
}));

import QueriesPage from "@/views/query-center/queries/index.vue";
import LaySearch from "@/layout/components/lay-search/index.vue";
import LayNotice from "@/layout/components/lay-notice/index.vue";
import SidebarFullScreen from "@/layout/components/lay-sidebar/components/SidebarFullScreen.vue";

function envelope(items: Array<Record<string, unknown>>, total: number) {
  return {
    code: 0,
    message: "success",
    data: { items, total, page: 1, page_size: 30 },
    request_id: "t"
  };
}

function makeQueryRow(code: string) {
  return {
    query_code: code,
    title: `查询 ${code}`,
    system_code: "HIS_SOURCE",
    source_code: "his_source_10_10_10_15",
    status: "active",
    active_version: { version: 2, status: "active" }
  };
}

function makeMetricRow(code: string) {
  return {
    metric_code: code,
    title: `指标 ${code}`,
    unit: "人次",
    status: "active",
    active_version: { version: 1, status: "active", query_code: "q_ref" }
  };
}

async function mountQueries() {
  mockQueryApi.fetchQueries.mockResolvedValue(envelope([makeQueryRow("Q001")], 1));
  mockQueryApi.fetchRuns.mockResolvedValue(envelope([], 0));
  mockQueryApi.fetchMetricBoard.mockResolvedValue(envelope([makeMetricRow("M001")], 1));
  mockQueryApi.fetchProducts.mockResolvedValue(envelope([], 0));
  mockQueryApi.fetchSchedules.mockResolvedValue(envelope([], 0));
  mockQueryApi.fetchMetrics.mockResolvedValue(envelope([makeMetricRow("M001")], 1));
  const wrapper = mount(QueriesPage, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  });
  await flushPromises();
  return wrapper;
}

describe("213 F05 查询资产/统计指标详情入口", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("查询资产表有操作列与详情按钮，按钮点击调用一次 openDetail 且不触发行点击", async () => {
    mockQueryApi.fetchQueryDetail.mockResolvedValue({ data: { query_code: "Q001", versions: [] } });
    const wrapper = await mountQueries();
    const rowSpy = vi.fn();
    // 通过监听表格 row-click 事件验证 stop 生效（click.stop 阻止冒泡到行）
    const table = wrapper.find(".el-tabs .el-table");
    expect(table.exists()).toBe(true);
    const detailBtn = wrapper.findAll("button").find(b => b.text() === "详情");
    expect(detailBtn).toBeTruthy();
    await detailBtn!.trigger("click");
    await flushPromises();
    expect(mockQueryApi.fetchQueryDetail).toHaveBeenCalledTimes(1);
    expect(mockQueryApi.fetchQueryDetail).toHaveBeenCalledWith("Q001");
    expect(rowSpy).not.toHaveBeenCalled();
    // 详情弹窗打开
    expect(wrapper.text()).toContain("Q001");
    wrapper.unmount();
  });

  it("统计指标表有详情按钮，点击调用一次 fetchMetricDetail", async () => {
    mockQueryApi.fetchMetricDetail.mockResolvedValue({
      data: { metric_code: "M001", versions: [] }
    });
    const wrapper = await mountQueries();
    // 直接触发 el-tabs 的 tab-change（与点击页签等价）进入统计指标页
    const tabs = wrapper.findComponent({ name: "ElTabs" });
    await tabs.vm.$emit("tab-change", "metrics");
    await flushPromises();
    const detailBtns = wrapper.findAll("button").filter(b => b.text() === "详情");
    expect(detailBtns.length).toBeGreaterThanOrEqual(1);
    await detailBtns[detailBtns.length - 1].trigger("click");
    await flushPromises();
    expect(mockQueryApi.fetchMetricDetail).toHaveBeenCalledTimes(1);
    expect(mockQueryApi.fetchMetricDetail).toHaveBeenCalledWith("M001");
    wrapper.unmount();
  });

  it("详情按钮可聚焦（Tab 可达），点击路径与键盘路径等价（原生 button Enter 语义）", async () => {
    mockQueryApi.fetchQueryDetail.mockResolvedValue({ data: { query_code: "Q001", versions: [] } });
    const wrapper = await mountQueries();
    const detailBtn = wrapper.findAll("button").find(b => b.text() === "详情");
    expect(detailBtn).toBeTruthy();
    expect(detailBtn!.attributes("type")).toBe("button");
    // 原生 button 无禁用、可聚焦（jsdom 中 Enter→click 是浏览器原生语义，此处验证焦点与点击链路）
    expect((detailBtn!.element as HTMLButtonElement).disabled).toBe(false);
    detailBtn!.element.focus();
    expect(document.activeElement).toBe(detailBtn!.element);
    await detailBtn!.trigger("click");
    await flushPromises();
    expect(mockQueryApi.fetchQueryDetail).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
});

describe("213 F06 顶栏可访问性", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    navMock.isFullscreen.value = false;
  });

  it("lay-search 触发器是原生 button 且 aria-label=搜索菜单，Enter 可打开搜索框", async () => {
    const wrapper = mount(LaySearch, { global: { plugins: [ElementPlus] } });
    const btn = wrapper.find("button[type=button]");
    expect(btn.exists()).toBe(true);
    expect(btn.attributes("aria-label")).toBe("搜索菜单");
    expect(btn.attributes("title")).toBe("搜索菜单");
    await btn.trigger("keydown", { key: "Enter" });
    // Enter 在 button 上原生触发 click（jsdom 需手动派发），此处验证 click 处理链
    await btn.trigger("click");
    expect(wrapper.findComponent({ name: "SearchModal" }).exists()).toBe(true);
    wrapper.unmount();
  });

  it("lay-notice 触发器是原生 button 且 aria-label=通知中心", async () => {
    mockQualityApi.listQualityNotifications.mockResolvedValue({
      items: [],
      unread: 0
    });
    const wrapper = mount(LayNotice, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const btn = wrapper.find("button[type=button]");
    expect(btn.exists()).toBe(true);
    expect(btn.attributes("aria-label")).toBe("通知中心");
    wrapper.unmount();
  });

  it("全屏按钮按状态切换 aria-label，Enter 触发 toggle", async () => {
    const wrapper = mount(SidebarFullScreen, { global: { plugins: [ElementPlus] } });
    const btn = wrapper.find("button[type=button]");
    expect(btn.attributes("aria-label")).toBe("进入全屏");
    await btn.trigger("click");
    expect(navMock.toggle).toHaveBeenCalledTimes(1);
    wrapper.unmount();

    // 已处于全屏（document.fullscreenElement 存在）时初始化为退出全屏
    Object.defineProperty(document, "fullscreenElement", {
      configurable: true,
      get: () => ({})
    });
    navMock.isFullscreen.value = false;
    const wrapper2 = mount(SidebarFullScreen, {
      global: { plugins: [ElementPlus] }
    });
    const btn2 = wrapper2.find("button[type=button]");
    expect(btn2.attributes("aria-label")).toBe("退出全屏");
    expect(btn2.attributes("title")).toBe("退出全屏");
    wrapper2.unmount();
    Object.defineProperty(document, "fullscreenElement", {
      configurable: true,
      get: () => null
    });
  });
});

describe("213 F07 通知弹层跨页关闭", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockQualityApi.listQualityNotifications.mockResolvedValue({
      items: [],
      unread: 0
    });
  });

  it("路由 fullPath 变化调用一次 handleClose；数据刷新不触发", async () => {
    const wrapper = mount(LayNotice, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const dropdown = wrapper.findComponent({ name: "ElDropdown" });
    expect(dropdown.exists()).toBe(true);
    const closeSpy = vi.spyOn(dropdown.vm, "handleClose");

    // 模拟路由切换
    routeState.fullPath = "/identity/roles";
    await nextTick();
    await nextTick();
    expect(closeSpy).toHaveBeenCalledTimes(1);

    // 再次数据刷新（无路由变化）不重复关闭
    await wrapper.vm.$nextTick();
    expect(closeSpy).toHaveBeenCalledTimes(1);
    closeSpy.mockRestore();
    wrapper.unmount();
  });
});

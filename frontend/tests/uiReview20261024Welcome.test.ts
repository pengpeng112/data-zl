/**
 * 213 F02 回归：运行总览"最近工作台"关注项四态分离。
 *
 * 缺陷：summary 成功且健康检查正常、真实空数据时仍显示"等待指标加载/确认后端可用"。
 * 四态：首次加载中 / 加载失败 / 成功但空 / 成功有活动项。
 * 核心断言：健康正常 + 真实 0 数据时不得出现"等待指标加载"与"确认后端可用"。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";

const mockApi = vi.hoisted(() => ({
  getDashboardSummary: vi.fn(),
  getPlatformHealth: vi.fn()
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({}),
  useRouter: () => ({ push: vi.fn() })
}));

vi.mock("@/api/asset", () => ({
  getDashboardSummary: mockApi.getDashboardSummary
}));

vi.mock("@/api/ops", () => ({
  getPlatformHealth: mockApi.getPlatformHealth
}));

// echarts 在 jsdom 无法可靠初始化，用轻量桩替换图表组件；被测状态机在 Welcome 自身
vi.mock("@/components/ReChart/index.vue", () => ({
  default: { name: "ReChart", props: ["option", "height"], template: "<div class=\"chart-stub\" />" }
}));

import Welcome from "@/views/welcome/index.vue";

function emptySummary() {
  return {
    data: {
      generated_at: "2026-10-26T10:00:00Z",
      assets: { tables: 0, columns: 0, relations: 0, domains: 0 },
      systems: 0,
      sources_enabled: 0,
      sources_total: 0,
      persons: 0,
      departments: 0,
      identity_diffs_open: 0,
      quality_rules: 0,
      quality_findings_open: 0,
      quality_last_run: null,
      metadata_snapshots: 0,
      domain_top: [],
      relation_by_confidence: [],
      schema_top: [],
      quality_run_trend: [],
      activities: []
    }
  };
}

/** 读取"最近工作台"卡片内全部活动项文本 */
function activityText(wrapper: ReturnType<typeof mount>): string {
  const list = wrapper.find(".activity-list");
  return list.exists() ? list.text() : "";
}

describe("213 F02 运行总览关注项四态", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.getPlatformHealth.mockResolvedValue({
      data: { status: "ok", database: "connected" }
    });
  });

  it("加载中：显示正在加载运行指标，而非等待指标加载", async () => {
    mockApi.getDashboardSummary.mockReturnValue(new Promise(() => undefined));
    const wrapper = mount(Welcome, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const text = activityText(wrapper);
    expect(text).toContain("正在加载运行指标");
    expect(text).not.toContain("等待指标加载");
    wrapper.unmount();
  });

  it("失败：显示运行指标加载失败与真实错误及刷新指引", async () => {
    mockApi.getDashboardSummary.mockRejectedValue({
      response: { data: { message: "数据库连接超时" } }
    });
    const wrapper = mount(Welcome, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const text = activityText(wrapper);
    expect(text).toContain("运行指标加载失败");
    expect(text).toContain("数据库连接超时");
    expect(text).toContain("刷新");
    expect(text).not.toContain("等待指标加载");
    wrapper.unmount();
  });

  it("成功但空数组：显示暂无关注项，不再误报等待加载/后端不可用", async () => {
    mockApi.getDashboardSummary.mockResolvedValue(emptySummary());
    const wrapper = mount(Welcome, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const text = activityText(wrapper);
    expect(text).toContain("暂无关注项");
    expect(text).toContain("当前没有需要处理的运行事项");
    // F02 核心断言：健康正常 + 真实 0 数据时的旧误导文案不得出现
    expect(text).not.toContain("等待指标加载");
    expect(text).not.toContain("确认已登录且后端可用");
    wrapper.unmount();
  });

  it("成功有活动项：渲染真实关注项", async () => {
    const sum = emptySummary();
    sum.data.activities = [
      {
        title: "待处理质量告警",
        desc: "3 个开放问题",
        status: "3",
        tone: "warning",
        href: "/quality/issues"
      }
    ];
    mockApi.getDashboardSummary.mockResolvedValue(sum);
    const wrapper = mount(Welcome, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const text = activityText(wrapper);
    expect(text).toContain("待处理质量告警");
    expect(text).not.toContain("暂无关注项");
    expect(text).not.toContain("等待指标加载");
    wrapper.unmount();
  });
});

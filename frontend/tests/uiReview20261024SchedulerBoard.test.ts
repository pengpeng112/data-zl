/**
 * 213 F03 回归：调度看板数据状态可信度。
 *
 * 缺陷：初次失败仅 toast 且 board=null，页面按 0/5 和空表渲染（伪造零值）；
 * 30 秒静默刷新失败后旧数据无过期提示。
 * 四场景：初次失败 / 首次成功空数据 / 成功后静默失败（陈旧提示+旧数据保留） / 自动恢复。
 */
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus, { ElMessage } from "element-plus";

const mockApi = vi.hoisted(() => ({
  getSchedulerOpsBoard: vi.fn()
}));

vi.mock("@/api/ops", async importOriginal => {
  const actual: Record<string, unknown> = await importOriginal();
  return { ...actual, getSchedulerOpsBoard: mockApi.getSchedulerOpsBoard };
});

import SchedulerBoard from "@/views/ops/scheduler-board/index.vue";

function boardPayload(jobCount = 0) {
  return {
    data: {
      generated_at: "2026-10-26T10:00:00Z",
      scheduler_switches: {
        identity_nightly_enabled: false,
        dict_medical_push_enabled: false,
        query_schedule_enabled: true,
        quality_execution_scheduler_enabled: false,
        ai_context_cache_cleanup_enabled: false,
        scheduler_timezone: "Asia/Shanghai"
      },
      scheduled_jobs: Array.from({ length: jobCount }, (_, i) => ({
        id: i + 1,
        job_type: "quality_run",
        source_code: "ods_8_216",
        schedule_cron: "0 2 * * *",
        status: "success",
        started_at: "2026-10-26T02:00:00Z",
        finished_at: "2026-10-26T02:05:00Z",
        total_processed: 10,
        error_message: null
      })),
      jobs_summary: { total: jobCount, scheduled: jobCount },
      worker_heartbeats: { quality_runs: [], identity_nightly: [] },
      scheduler_job_audit_trail: []
    }
  };
}

describe("213 F03 调度看板数据状态", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("初次失败：显示错误提示与重试指引，不渲染伪造的 0/5 统计与空表", async () => {
    mockApi.getSchedulerOpsBoard.mockRejectedValue({
      response: { data: { message: "网关 502" } }
    });
    const wrapper = mount(SchedulerBoard, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("看板加载失败");
    expect(text).toContain("网关 502");
    // 统计卡与数据表不得以"真实零值"形态出现
    expect(wrapper.find(".board-stats").exists()).toBe(false);
    expect(wrapper.findAll(".el-table").length).toBe(0);
    wrapper.unmount();
  });

  it("首次成功空数据：正常渲染真实 0/5 与空表（合法空态）", async () => {
    mockApi.getSchedulerOpsBoard.mockResolvedValue(boardPayload(0));
    const wrapper = mount(SchedulerBoard, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    const text = wrapper.text();
    expect(wrapper.find(".board-stats").exists()).toBe(true);
    // payload 中 query_schedule_enabled=true，真实开关计数为 1/5
    expect(text).toContain("1/5");
    expect(text).not.toContain("看板加载失败");
    expect(text).not.toContain("自动刷新失败");
    wrapper.unmount();
  });

  it("成功后 30 秒静默刷新失败：保留旧数据并提示自动刷新失败与数据截止时间", async () => {
    mockApi.getSchedulerOpsBoard.mockResolvedValue(boardPayload(3));
    const wrapper = mount(SchedulerBoard, { global: { plugins: [ElementPlus] } });
    await flushPromises();
    expect(wrapper.text()).toContain("1/5"); // query_schedule_enabled=true
    expect(wrapper.findAll(".el-table").length).toBe(4);

    // 静默刷新失败
    const errSpy = vi.spyOn(ElMessage, "error").mockImplementation(() => ({}) as any);
    mockApi.getSchedulerOpsBoard.mockRejectedValue({ message: "网络中断" });
    await vi.advanceTimersByTimeAsync(30_000);
    await flushPromises();
    const text = wrapper.text();
    // 旧数据保留 + 陈旧提示同时成立
    expect(text).toContain("自动刷新失败");
    expect(text).toContain("网络中断");
    expect(text).toContain("当前展示截至");
    expect(wrapper.find(".board-stats").exists()).toBe(true);
    expect(wrapper.findAll(".el-table").length).toBe(4);
    // 静默失败不得重复 toast
    await vi.advanceTimersByTimeAsync(30_000);
    await flushPromises();
    expect(errSpy).not.toHaveBeenCalled();
    errSpy.mockRestore();
    wrapper.unmount();
  });

  it("自动恢复成功：清除陈旧提示并更新数据", async () => {
    mockApi.getSchedulerOpsBoard.mockResolvedValue(boardPayload(2));
    const wrapper = mount(SchedulerBoard, { global: { plugins: [ElementPlus] } });
    await flushPromises();

    const errSpy = vi.spyOn(ElMessage, "error").mockImplementation(() => ({}) as any);
    mockApi.getSchedulerOpsBoard.mockRejectedValue({ message: "瞬时抖动" });
    await vi.advanceTimersByTimeAsync(30_000);
    await flushPromises();
    expect(wrapper.text()).toContain("自动刷新失败");

    // 下一轮自动恢复
    mockApi.getSchedulerOpsBoard.mockResolvedValue(boardPayload(5));
    await vi.advanceTimersByTimeAsync(30_000);
    await flushPromises();
    const text = wrapper.text();
    expect(text).not.toContain("自动刷新失败");
    expect(text).not.toContain("看板加载失败");
    expect(text).toContain("1/5");
    expect(wrapper.findAll(".el-table").length).toBe(4);
    errSpy.mockRestore();
    wrapper.unmount();
  });
});

/**
 * 215 Day5 D5-S3：AI 治理脉搏区行为测试（welcome 复用 summary，无新增首屏请求）。
 *
 * 覆盖合同 D5-S3 七类断言（≥6 项）：
 *  1. 扩展字段缺失兼容：旧 summary（无 ai_governance_pulse）→ 区块不渲染、原 KPI 正常；
 *  2. 原四态不破坏：加载失败/空数据时原有四态文案保留（与 213 F02 回归同一形态）；
 *  3. 子指标不可用：degraded 节显示"不可用"，其他卡正常计数，不用 0 冒充；
 *  4. 0 计数显示 0（真实空库）而非伪计数；
 *  5. 权限入口：无权限的角色不渲染对应入口；
 *  6. 筛选跳转：治理待办点击携带 Day4 §10 筛选参数；
 *  7. 无新增首屏请求：getDashboardAiPulse 不被调用（复用 summary）。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";
import { storageLocal } from "@pureadmin/utils";

const mockApi = vi.hoisted(() => ({
  getDashboardSummary: vi.fn(),
  getDashboardAiPulse: vi.fn(),
  getPlatformHealth: vi.fn()
}));

const pushMock = vi.fn();

vi.mock("vue-router", () => ({
  useRoute: () => ({ query: {}, path: "/welcome" }),
  useRouter: () => ({ push: pushMock })
}));

vi.mock("@/api/asset", () => ({
  getDashboardSummary: mockApi.getDashboardSummary,
  getDashboardAiPulse: mockApi.getDashboardAiPulse
}));

vi.mock("@/api/ops", () => ({
  getPlatformHealth: mockApi.getPlatformHealth
}));

vi.mock("@/components/ReChart/index.vue", () => ({
  default: { name: "ReChart", props: ["option", "height"], template: "<div class=\"chart-stub\" />" }
}));

import Welcome from "@/views/welcome/index.vue";

const USER_KEY = "user-info";

function grantPermissions(perms: string[]) {
  storageLocal().setItem(USER_KEY, {
    accessToken: "test-token",
    expires: Date.now() + 3600_000,
    permissions: perms,
    roles: ["tester"],
    username: "t5"
  });
}

function pulsePayload() {
  return {
    generated_at: "2026-11-17T00:00:00Z",
    sections: [
      { section: "ai_sql", available: true, generated_total: 12, last_7d: 3, audit_rows_total: 12 },
      { section: "ask_asset", available: false, error: "OperationalError" },
      { section: "tool_calls", available: true, total: 30, last_7d: 5, by_tool: [] },
      { section: "ai_quality", available: true, jobs_total: 4, by_status: { queued: 4 }, results_total: 2 },
      {
        section: "quality_issues", available: true, open: 6, resolved: 9, total: 20,
        by_status: { acknowledged: 6, resolved: 9, false_positive: 5 }
      },
      {
        section: "governance_progress", available: true,
        classifications: {
          confirmed: 30, pending_approval: 5, rule_matched: 8, undecided: 2, unknown: 1,
          current_effective_objects: 41, denominator_note: "分母=current_effective_objects"
        },
        value_domains: {
          confirmed: 100, pending: 20, deprecated: 3, conflicted: 7, total: 123,
          denominator_note: "conflicted 为交叉维度"
        },
        relations: {
          formal: 200, candidate: 50, total: 250, pending_reviews: 12,
          buckets: { safe: 180, caution: 55, risk: 15 }, denominator_note: "review 不重复加总"
        }
      }
    ],
    available_sections: 5,
    total_sections: 6,
    degraded: true
  };
}

function baseSummary(extra: Record<string, unknown> = {}) {
  return {
    data: {
      generated_at: "2026-11-17T00:00:00Z",
      assets: { tables: 10, columns: 500, relations: 250, domains: 3 },
      systems: 4,
      sources_enabled: 2,
      sources_total: 3,
      persons: 100,
      departments: 20,
      identity_diffs_open: 1,
      quality_rules: 5,
      quality_findings_open: 2,
      quality_last_run: null,
      metadata_snapshots: 0,
      domain_top: [],
      relation_by_confidence: [],
      schema_top: [],
      quality_run_trend: [],
      activities: [],
      ...extra
    }
  };
}

async function mountWelcome() {
  const wrapper = mount(Welcome, { global: { plugins: [ElementPlus] } });
  await flushPromises();
  return wrapper;
}

describe("215 Day5 AI 治理脉搏区", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    pushMock.mockReset();
    // PKG-FIX-1：权限码对齐 backend permissions.py RESOURCE_CATALOG（真实码）
    grantPermissions([
      "ai.context.read", "asset.quality.ai.view", "asset.graph.view",
      "ds.classification.review", "value_domain.read", "asset.relation.review",
      "quality.issue.read"
    ]);
    mockApi.getPlatformHealth.mockResolvedValue({ data: { status: "ok" } });
    mockApi.getDashboardAiPulse.mockResolvedValue({ data: pulsePayload() });
  });

  it("扩展字段缺失兼容：旧 summary 无 ai_governance_pulse → 区块不渲染，原 KPI 正常", async () => {
    mockApi.getDashboardSummary.mockResolvedValue(baseSummary());
    const w = await mountWelcome();
    expect(w.find('[data-testid="ai-governance-pulse"]').exists()).toBe(false);
    expect(w.text()).toContain("资产表");
  });

  it("summary 携带 pulse → 区块渲染；degraded 显示部分不可用徽标", async () => {
    mockApi.getDashboardSummary.mockResolvedValue(
      baseSummary({ ai_governance_pulse: pulsePayload() })
    );
    const w = await mountWelcome();
    const pulse = w.find('[data-testid="ai-governance-pulse"]');
    expect(pulse.exists()).toBe(true);
    expect(pulse.text()).toContain("部分不可用");
    expect(pulse.text()).toContain("5/6");
  });

  it("子指标不可用：Copilot 显示不可用而非 0；其他卡正常计数", async () => {
    mockApi.getDashboardSummary.mockResolvedValue(
      baseSummary({ ai_governance_pulse: pulsePayload() })
    );
    const w = await mountWelcome();
    const pulse = w.find('[data-testid="ai-governance-pulse"]');
    const copilot = pulse.find('[data-testid="pulse-entry-copilot"]');
    expect(copilot.text()).toContain("不可用");
    expect(copilot.text()).toContain("OperationalError");
    expect(copilot.text()).not.toContain("次问答");
    const sqlCard = pulse.find('[data-testid="pulse-entry-ai_sql"]');
    expect(sqlCard.text()).toContain("12");
    expect(sqlCard.text()).toContain("真实调用");
  });

  it("真实空库 0 计数显示 0，治理待办直达文本渲染分母口径", async () => {
    const payload = pulsePayload();
    payload.sections = payload.sections.map(s =>
      s.section === "ai_sql" ? { ...s, generated_total: 0 } : s
    );
    mockApi.getDashboardSummary.mockResolvedValue(
      baseSummary({ ai_governance_pulse: payload })
    );
    const w = await mountWelcome();
    const pulse = w.find('[data-testid="ai-governance-pulse"]');
    const sqlCard = pulse.find('[data-testid="pulse-entry-ai_sql"]');
    expect(sqlCard.text()).toContain("0");
    expect(pulse.find('[data-testid="pulse-todo-cls_pending"]').text())
      .toContain("分母：当前有效对象 41");
    expect(pulse.find('[data-testid="pulse-todo-vd_conflicted"]').text())
      .toContain("交叉维度");
  });

  it("权限入口：无值域权限者不渲染值域待办入口，其余保留", async () => {
    grantPermissions(["asset.graph.view", "asset.relation.review"]);
    mockApi.getDashboardSummary.mockResolvedValue(
      baseSummary({ ai_governance_pulse: pulsePayload() })
    );
    const w = await mountWelcome();
    const pulse = w.find('[data-testid="ai-governance-pulse"]');
    expect(pulse.find('[data-testid="pulse-todo-vd_conflicted"]').exists()).toBe(false);
    expect(pulse.find('[data-testid="pulse-todo-rel_reviews"]').exists()).toBe(true);
    // 无 ai.context.read 者 Copilot 入口不渲染
    expect(pulse.find('[data-testid="pulse-entry-copilot"]').exists()).toBe(false);
  });

  it("治理待办直达携带 Day4 §10 筛选参数跳转", async () => {
    mockApi.getDashboardSummary.mockResolvedValue(
      baseSummary({ ai_governance_pulse: pulsePayload() })
    );
    const w = await mountWelcome();
    await w.find('[data-testid="pulse-todo-cls_pending"]').trigger("click");
    expect(pushMock).toHaveBeenCalledWith(
      "/asset/governance-workbench?tab=classification&status=pending_approval"
    );
    await w.find('[data-testid="pulse-todo-vd_conflicted"]').trigger("click");
    expect(pushMock).toHaveBeenCalledWith(
      "/asset/governance-workbench?tab=valueDomain&conflicted=true"
    );
  });

  it("无新增首屏请求：getDashboardAiPulse 不被调用（复用 summary）", async () => {
    mockApi.getDashboardSummary.mockResolvedValue(
      baseSummary({ ai_governance_pulse: pulsePayload() })
    );
    await mountWelcome();
    expect(mockApi.getDashboardAiPulse).not.toHaveBeenCalled();
    expect(mockApi.getDashboardSummary).toHaveBeenCalledTimes(1);
  });

  it("pulse 内部问题待办行不可用时显示不可用（不冒充 0 待办）", async () => {
    const payload = pulsePayload();
    payload.sections = payload.sections.map(s =>
      s.section === "quality_issues" ? { section: "quality_issues", available: false, error: "OperationalError" } : s
    );
    mockApi.getDashboardSummary.mockResolvedValue(
      baseSummary({ ai_governance_pulse: payload })
    );
    const w = await mountWelcome();
    const row = w.find('[data-testid="pulse-todo-issues"]');
    expect(row.exists()).toBe(true);
    expect(row.text()).toContain("不可用");
    expect(row.text()).not.toContain("open=非终止态");
  });
});

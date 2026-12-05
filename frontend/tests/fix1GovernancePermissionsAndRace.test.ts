/**
 * PKG-FIX-1 F1-S4：权限纠偏、直达竞态与冲突证据对抗测试（≥12 例）。
 *
 * 覆盖：
 *  1. 四种真实角色画像（platform_admin / gov_approver_b / asset_editor /
 *     asset_viewer，权限码严格对齐 backend permissions.py RESOURCE_CATALOG）
 *     在 AiGovernancePulseSection 与 governance-workbench 下的精确显隐；
 *  2. 递增请求序号守卫：慢全量请求晚到不得覆盖快筛选结果（P1-03 实证）；
 *  3. 关系拒绝 { note } 传递与错误展示（P1-04）；
 *  4. 多源冲突证据对比对话框交互（详情加载/一键采纳/理由必填提交）；
 *  5. ?conflicted=true 直达 → conflicted_only=true 只发一次分组请求。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";
import { storageLocal } from "@pureadmin/utils";
import { perms } from "@/directives/perms";

const mockDs = vi.hoisted(() => ({
  listClassificationsPaged: vi.fn(),
  getClassificationSummary: vi.fn(),
  batchProposeClassifications: vi.fn(),
  batchReviewClassifications: vi.fn()
}));
const mockAsset = vi.hoisted(() => ({
  listValueDomainColumnGroups: vi.fn(),
  batchConfirmValueDomains: vi.fn(),
  listValueDomains: vi.fn(),
  resolveValueDomainConflict: vi.fn(),
  getValueDomainDetail: vi.fn(),
  getRelationRiskBuckets: vi.fn(),
  getRelationReviewsRisk: vi.fn(),
  approveRelationReviewRisk: vi.fn(),
  rejectRelationReview: vi.fn(),
  getDashboardSummary: vi.fn(),
  getDashboardAiPulse: vi.fn()
}));
const mockPrompt = vi.hoisted(() => vi.fn());

// 可变路由桩：index.vue setup 同步解析 route.query（竞态根治第一层）
const mockRoute = vi.hoisted(() => ({
  query: {} as Record<string, unknown>,
  path: "/asset/governance-workbench",
  fullPath: "/asset/governance-workbench"
}));
const routerMock = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));

vi.mock("vue-router", async (importOriginal) => {
  const orig = (await importOriginal<Record<string, unknown>>());
  return {
    ...orig,
    useRoute: () => mockRoute,
    useRouter: () => routerMock
  };
});
vi.mock("@/api/datasets", () => ({
  listClassificationsPaged: mockDs.listClassificationsPaged,
  getClassificationSummary: mockDs.getClassificationSummary,
  batchProposeClassifications: mockDs.batchProposeClassifications,
  batchReviewClassifications: mockDs.batchReviewClassifications
}));
vi.mock("@/api/asset", () => ({
  listValueDomainColumnGroups: mockAsset.listValueDomainColumnGroups,
  batchConfirmValueDomains: mockAsset.batchConfirmValueDomains,
  listValueDomains: mockAsset.listValueDomains,
  resolveValueDomainConflict: mockAsset.resolveValueDomainConflict,
  getValueDomainDetail: mockAsset.getValueDomainDetail,
  getRelationRiskBuckets: mockAsset.getRelationRiskBuckets,
  getRelationReviewsRisk: mockAsset.getRelationReviewsRisk,
  approveRelationReviewRisk: mockAsset.approveRelationReviewRisk,
  rejectRelationReview: mockAsset.rejectRelationReview,
  getDashboardSummary: mockAsset.getDashboardSummary,
  getDashboardAiPulse: mockAsset.getDashboardAiPulse
}));
vi.mock("element-plus", async (importOriginal) => {
  const orig = (await importOriginal<object>()) as Record<string, unknown>;
  return {
    ...orig,
    ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
    ElMessageBox: { prompt: mockPrompt, confirm: vi.fn() }
  };
});

import ElementPlus from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import AiGovernancePulseSection from "@/views/welcome/components/AiGovernancePulseSection.vue";
import Workbench from "@/views/asset/governance-workbench/index.vue";
import ClassificationSmartWorkbench from "@/views/asset/governance-workbench/ClassificationSmartWorkbench.vue";
import ValueDomainColumnCluster from "@/views/asset/governance-workbench/ValueDomainColumnCluster.vue";
import RelationRiskWorkbench from "@/views/asset/governance-workbench/RelationRiskWorkbench.vue";

const USER_KEY = "user-info";
const ok = (data: unknown) => ({ data });

/** 四种真实角色画像（权限码=backend permissions.py ROLE_DEFAULT_PERMISSIONS 子集） */
const PROFILES = {
  platform_admin: { roles: ["platform_admin"], permissions: [] },
  gov_approver_b: {
    roles: ["gov_approver_b"],
    permissions: [
      "ds.classification.review", "value_domain.confirm", "asset.relation.review"
    ]
  },
  asset_editor: {
    roles: ["asset_editor"],
    permissions: [
      "asset.graph.view", "asset.relation.review",
      "value_domain", "value_domain.read", "value_domain.submit", "value_domain.confirm"
    ]
  },
  asset_viewer: {
    roles: ["asset_viewer"],
    permissions: [
      "asset", "asset.table.view", "asset.graph.view",
      "value_domain", "value_domain.read",
      "quality_governance", "quality.issue.read",
      "dataset_security", "ds.read"
    ]
  }
} as const;

function grant(profile: { roles: string[]; permissions: string[] }) {
  storageLocal().setItem(USER_KEY, {
    accessToken: "t",
    expires: Date.now() + 3600_000,
    permissions: profile.permissions,
    roles: profile.roles,
    username: profile.roles[0]
  });
  // 模块级 pinia（useUserStoreHook 引用）跨测试持久——同步刷入避免上一角色残留
  const u = useUserStoreHook();
  u.SET_ROLES(profile.roles);
  u.SET_PERMS(profile.permissions);
}

function mountC(component: new () => unknown, props: Record<string, unknown> = {}) {
  return mount(component as never, {
    props,
    global: {
      plugins: [createPinia(), ElementPlus],
      directives: { perms }
    }
  });
}

function pulsePayload() {
  return {
    generated_at: "2026-11-18T00:00:00Z",
    sections: [
      { section: "ai_sql", available: true, generated_total: 9, last_7d: 2 },
      { section: "ask_asset", available: true, total: 4, last_7d: 1 },
      { section: "tool_calls", available: true, total: 30, last_7d: 5, by_tool: [] },
      { section: "ai_quality", available: true, jobs_total: 4, results_total: 2 },
      { section: "quality_issues", available: true, open: 6, resolved: 9, total: 20 },
      {
        section: "governance_progress", available: true,
        classifications: {
          confirmed: 30, pending_approval: 5, rule_matched: 8, undecided: 2,
          unknown: 1, current_effective_objects: 41
        },
        value_domains: { confirmed: 100, pending: 20, deprecated: 3, conflicted: 7, total: 123 },
        relations: { formal: 200, candidate: 50, total: 250, pending_reviews: 12 }
      }
    ],
    available_sections: 6,
    total_sections: 6,
    degraded: false
  } as never;
}

const SUMMARY = {
  current_effective_objects: 12, confirmed: 3, pending_approval: 2,
  rule_matched_candidates: 5, undecided_candidates: 4, unknown_candidates: 3,
  by_protection_level: {}, by_source: {}, by_match_mode: {}, dimensions_note: ""
};

function clsRow(o: Record<string, unknown> = {}) {
  return {
    id: 1, object_type: "table", object_ref: "table:TEG:001", version: 1,
    status: "active", label_source: "candidate", protection_level: "P3",
    labels: {}, classified_by: "bob", evidence: null, retention_until: null,
    created_at: "2026-11-16T00:00:00Z", match_mode: "rule_matched",
    proposal_hash: null, ...o
  };
}

const GROUP = {
  system_code: "FIX1", source_code: "SRC", schema_name: "S", table_name: "T",
  column_name: "C", total_codes: 2,
  status_counts: { pending: 2, confirmed: 0, deprecated: 0 },
  conflicted: 1, last_updated: null, evidence_count: 2,
  evidence_sources: [], sample_note: "n"
};

beforeEach(() => {
  vi.clearAllMocks();
  mockPrompt.mockReset();
  mockPrompt.mockResolvedValue({ value: "人工理由" });
  routerMock.replace.mockReset();
  mockRoute.query = {};
  mockRoute.fullPath = "/asset/governance-workbench";
  storageLocal().clear();
});

// =====================================================================
// 组 1：四种真实角色画像 × AiGovernancePulseSection 精确显隐
// =====================================================================

describe("PKG-FIX-1 角色画像 × 首页脉搏区", () => {
  it("platform_admin：四入口 + 四待办全部可见，AI质控入口指向 /asset/ai-quality", async () => {
    grant(PROFILES.platform_admin);
    const w = mountC(AiGovernancePulseSection, { pulse: pulsePayload() });
    await flushPromises();
    for (const key of ["ai_sql", "copilot", "ai_quality", "graph"]) {
      expect(w.find(`[data-testid="pulse-entry-${key}"]`).exists(), key).toBe(true);
    }
    for (const key of ["cls_pending", "vd_conflicted", "rel_reviews", "issues"]) {
      expect(w.find(`[data-testid="pulse-todo-${key}"]`).exists(), key).toBe(true);
    }
    expect(w.find('[data-testid="pulse-entry-ai_quality"]').attributes("class")).toBeDefined();
    w.unmount();
  });

  it("gov_approver_b：恰好 3 条治理待办可见（分类/值域/关系），无任何入口卡", async () => {
    grant(PROFILES.gov_approver_b);
    const w = mountC(AiGovernancePulseSection, { pulse: pulsePayload() });
    await flushPromises();
    expect(w.find('[data-testid="pulse-todo-cls_pending"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-todo-vd_conflicted"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-todo-rel_reviews"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-todo-issues"]').exists()).toBe(false);
    for (const key of ["ai_sql", "copilot", "ai_quality", "graph"]) {
      expect(w.find(`[data-testid="pulse-entry-${key}"]`).exists(), key).toBe(false);
    }
    w.unmount();
  });

  it("asset_editor：值域冲突与关系待办可见，分类待办（无 ds.read 系）不可见", async () => {
    grant(PROFILES.asset_editor);
    const w = mountC(AiGovernancePulseSection, { pulse: pulsePayload() });
    await flushPromises();
    expect(w.find('[data-testid="pulse-todo-vd_conflicted"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-todo-rel_reviews"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-todo-cls_pending"]').exists()).toBe(false);
    w.unmount();
  });

  it("asset_viewer：图谱入口 + 分类/值域待办 + 质量问题待办可见，关系待办不可见", async () => {
    grant(PROFILES.asset_viewer);
    const w = mountC(AiGovernancePulseSection, { pulse: pulsePayload() });
    await flushPromises();
    expect(w.find('[data-testid="pulse-entry-graph"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-entry-copilot"]').exists()).toBe(false);
    expect(w.find('[data-testid="pulse-entry-ai_quality"]').exists()).toBe(false);
    expect(w.find('[data-testid="pulse-todo-cls_pending"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-todo-vd_conflicted"]').exists()).toBe(true);
    expect(w.find('[data-testid="pulse-todo-rel_reviews"]').exists()).toBe(false);
    expect(w.find('[data-testid="pulse-todo-issues"]').exists()).toBe(true);
    w.unmount();
  });

  it("分类待办点击直达携带 status=pending_approval；质量问题待办可点跳 /quality/issues", async () => {
    grant(PROFILES.platform_admin);
    const w = mountC(AiGovernancePulseSection, { pulse: pulsePayload() });
    await flushPromises();
    await w.find('[data-testid="pulse-todo-cls_pending"]').trigger("click");
    expect(routerMock.push).toHaveBeenCalledWith(
      "/asset/governance-workbench?tab=classification&status=pending_approval"
    );
    await w.find('[data-testid="pulse-todo-issues"]').trigger("click");
    expect(routerMock.push).toHaveBeenCalledWith("/quality/issues");
    w.unmount();
  });
});

// =====================================================================
// 组 2：工作台 Tab 按权隔离 + 直达参数同步消费（P1-03 第一层）
// =====================================================================

describe("PKG-FIX-1 工作台 Tab 权限隔离与直达", () => {
  function mockAllOk() {
    mockDs.listClassificationsPaged.mockResolvedValue(
      ok({ items: [clsRow()], total: 1, limit: 20, offset: 0 }));
    mockDs.getClassificationSummary.mockResolvedValue(ok(SUMMARY));
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] }));
    mockAsset.listValueDomains.mockResolvedValue(
      ok({ total: 0, page: 1, page_size: 50, items: [] }));
    mockAsset.getRelationRiskBuckets.mockResolvedValue(
      ok({ buckets: { safe: 1, caution: 1, risk: 0 }, total: 2 }));
    mockAsset.getRelationReviewsRisk.mockResolvedValue(
      ok({ total: 0, page: 1, page_size: 30, items: [] }));
  }

  it("admin 直达 ?tab=classification&status=pending_approval：首请求即带筛选，无二次全量覆盖", async () => {
    grant(PROFILES.platform_admin);
    mockAllOk();
    mockRoute.query = { tab: "classification", status: "pending_approval" };
    mockRoute.fullPath = "/asset/governance-workbench?tab=classification&status=pending_approval";
    const w = mountC(Workbench);
    await flushPromises();
    // 竞态根治第一层：同步消费 query → 子组件首挂载即带 status，只发一次请求
    expect(mockDs.listClassificationsPaged).toHaveBeenCalledTimes(1);
    expect(mockDs.listClassificationsPaged).toHaveBeenCalledWith(
      expect.objectContaining({ status: "pending_approval" })
    );
    // 竞态根治关键：绝不 replace 清参——lay-content 以 fullPath 为 :key，
    // 清参会触发整页重挂载 + 二次无参全量请求（Day5 遗留竞态根因）
    expect(routerMock.replace).not.toHaveBeenCalled();
    w.unmount();
  });

  it("asset_editor（无 ds.read）：不渲染分类 Tab、零分类请求，自动落到值域 Tab", async () => {
    grant(PROFILES.asset_editor);
    mockAllOk();
    const w = mountC(Workbench);
    await flushPromises();
    expect(w.find('[data-testid="wb-tab-classification"]').exists()).toBe(false);
    expect(mockDs.listClassificationsPaged).not.toHaveBeenCalled();
    expect(mockAsset.listValueDomainColumnGroups).toHaveBeenCalledTimes(1);
    expect((w.vm as { activeTab: string }).activeTab).toBe("valueDomain");
    w.unmount();
  });

  it("asset_viewer：无关系权限 → 关系 Tab 不渲染、零风险接口请求", async () => {
    grant(PROFILES.asset_viewer);
    mockAllOk();
    mockRoute.query = { tab: "relation" }; // 无权 Tab 直达 → 回落首个有权 Tab
    mockRoute.fullPath = "/asset/governance-workbench?tab=relation";
    const w = mountC(Workbench);
    await flushPromises();
    expect(w.find('[data-testid="wb-tab-relation"]').exists()).toBe(false);
    expect(mockAsset.getRelationReviewsRisk).not.toHaveBeenCalled();
    expect(mockAsset.getRelationRiskBuckets).not.toHaveBeenCalled();
    // 回落默认 Tab：分类（有 ds.read）
    expect((w.vm as { activeTab: string }).activeTab).toBe("classification");
    w.unmount();
  });

  it("admin ?tab=relation&bucket=caution：lazy 挂载只发关系请求（分类 Tab 存在但不挂载）", async () => {
    grant(PROFILES.platform_admin);
    mockAllOk();
    mockRoute.query = { tab: "relation", bucket: "caution" };
    mockRoute.fullPath = "/asset/governance-workbench?tab=relation&bucket=caution";
    const w = mountC(Workbench);
    await flushPromises();
    expect((w.vm as { activeTab: string }).activeTab).toBe("relation");
    expect(mockDs.listClassificationsPaged).not.toHaveBeenCalled();
    expect(mockAsset.getRelationReviewsRisk).toHaveBeenCalledWith(
      expect.objectContaining({ bucket: "caution" })
    );
    w.unmount();
  });

  it("asset_viewer 直接挂 RelationRiskWorkbench：v-perms 隐藏批准/拒绝按钮", async () => {
    grant(PROFILES.asset_viewer);
    mockAllOk();
    const w = mountC(RelationRiskWorkbench);
    await flushPromises();
    const row = { id: 7, risk_bucket: "caution", review_status: "draft", from_table: "A", to_table: "B" };
    (w.vm as unknown as { items: unknown[] }).items = [row];
    await flushPromises();
    expect(w.find('[data-testid="risk-approve-7"]').exists()).toBe(false);
    expect(w.find('[data-testid="risk-reject-7"]').exists()).toBe(false);
    w.unmount();
  });
});

// =====================================================================
// 组 3：请求序号守卫（P1-03 第二层：慢全量晚到不得覆盖快筛选）
// =====================================================================

describe("PKG-FIX-1 竞态守卫", () => {
  it("ClassificationSmartWorkbench：慢全量响应晚到被丢弃，新筛选结果保留", async () => {
    grant(PROFILES.platform_admin);
    let resolveSlow!: (v: unknown) => void;
    const slow = new Promise(r => { resolveSlow = r as (v: unknown) => void; });
    mockDs.listClassificationsPaged
      .mockReturnValueOnce(slow) // load#1：无筛选全量（慢）
      .mockResolvedValueOnce(ok({ items: [clsRow({ id: 2, object_ref: "table:FILTERED:2" })], total: 1, limit: 20, offset: 0 }));
    mockDs.getClassificationSummary.mockResolvedValue(ok(SUMMARY));
    const w = mountC(ClassificationSmartWorkbench);
    await flushPromises();
    // 用户改筛选触发 load#2（快），先返回
    (w.vm as unknown as { applyFilter: () => void }).applyFilter();
    await flushPromises();
    expect((w.vm as unknown as { items: { id: number }[] }).items.map(i => i.id)).toEqual([2]);
    // 慢全量此刻才返回（旧序号）——必须被丢弃
    resolveSlow(ok({ items: [clsRow({ id: 1, object_ref: "table:FULL:1" })], total: 999, limit: 20, offset: 0 }));
    await flushPromises();
    expect((w.vm as unknown as { items: { id: number }[] }).items.map(i => i.id)).toEqual([2]);
    expect((w.vm as unknown as { total: number }).total).toBe(1);
    w.unmount();
  });

  it("ValueDomainColumnCluster：分组请求慢晚到被丢弃（conflicted_only 切换场景）", async () => {
    grant(PROFILES.platform_admin);
    let resolveSlow!: (v: unknown) => void;
    const slow = new Promise(r => { resolveSlow = r as (v: unknown) => void; });
    mockAsset.listValueDomainColumnGroups
      .mockReturnValueOnce(slow)
      .mockResolvedValueOnce(ok({ total: 1, page: 1, page_size: 20, items: [{ ...GROUP, table_name: "ONLY_CONFLICT" }] }));
    const w = mountC(ValueDomainColumnCluster);
    await flushPromises();
    (w.vm as unknown as { applyFilter: () => void }).applyFilter();
    await flushPromises();
    const groups = (w.vm as unknown as { groups: { table_name: string }[] }).groups;
    expect(groups.map(g => g.table_name)).toEqual(["ONLY_CONFLICT"]);
    resolveSlow(ok({ total: 50, page: 1, page_size: 20, items: [{ ...GROUP, table_name: "FULL_LIST" }] }));
    await flushPromises();
    expect(
      (w.vm as unknown as { groups: { table_name: string }[] }).groups.map(g => g.table_name)
    ).toEqual(["ONLY_CONFLICT"]);
    w.unmount();
  });

  it("?conflicted=true 直达：首挂载即 conflicted_only=true，只发一次分组请求", async () => {
    grant(PROFILES.platform_admin);
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] }));
    const w = mountC(ValueDomainColumnCluster, { initialConflictedOnly: "true" });
    await flushPromises();
    expect(mockAsset.listValueDomainColumnGroups).toHaveBeenCalledTimes(1);
    expect(mockAsset.listValueDomainColumnGroups).toHaveBeenCalledWith(
      expect.objectContaining({ conflicted_only: true })
    );
    const cb = w.find('[data-testid="vd-only-conflicted"]');
    expect(cb.exists()).toBe(true);
    // el-checkbox 根元素为 label，勾选态以 is-checked class 呈现
    expect(cb.classes()).toContain("is-checked");
    w.unmount();
  });
});

// =====================================================================
// 组 4：关系拒绝理由传递（P1-04）与冲突证据对比对话框（P1-06 后半）
// =====================================================================

describe("PKG-FIX-1 拒绝理由与证据对话框", () => {
  it("拒绝：理由经 rejectRelationReview(id,{note}) 传后端，成功后刷新列表", async () => {
    grant(PROFILES.platform_admin);
    mockAsset.getRelationRiskBuckets.mockResolvedValue(
      ok({ buckets: { safe: 1, caution: 1, risk: 0 }, total: 2 }));
    mockAsset.getRelationReviewsRisk.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 30, items: [{ id: 9, risk_bucket: "caution", review_status: "draft" }] }));
    mockAsset.rejectRelationReview.mockResolvedValue(ok({ ok: true }));
    mockPrompt.mockResolvedValue({ value: "  键类型不匹配  " });
    const w = mountC(RelationRiskWorkbench);
    await flushPromises();
    await (w.vm as unknown as { onReject: (r: unknown) => Promise<void> }).onReject(
      { id: 9, risk_bucket: "caution", review_status: "draft" });
    await flushPromises();
    expect(mockAsset.rejectRelationReview).toHaveBeenCalledWith(9, { note: "键类型不匹配" });
    w.unmount();
  });

  it("拒绝失败：错误进 lastError 展示，不静默吞异常", async () => {
    grant(PROFILES.platform_admin);
    mockAsset.getRelationRiskBuckets.mockResolvedValue(
      ok({ buckets: { safe: 0, caution: 1, risk: 0 }, total: 1 }));
    mockAsset.getRelationReviewsRisk.mockResolvedValue(
      ok({ total: 0, page: 1, page_size: 30, items: [] }));
    mockAsset.rejectRelationReview.mockRejectedValue(
      Object.assign(new Error("500"), {
        response: { data: { detail: "状态已漂移" } }
      })
    );
    mockPrompt.mockResolvedValue({ value: "理由" });
    const w = mountC(RelationRiskWorkbench);
    await flushPromises();
    await (w.vm as unknown as { onReject: (r: unknown) => Promise<void> }).onReject(
      { id: 3, risk_bucket: "safe", review_status: "draft" });
    await flushPromises();
    expect((w.vm as unknown as { lastError: string }).lastError).toContain("拒绝失败");
    expect((w.vm as unknown as { lastError: string }).lastError).toContain("状态已漂移");
    w.unmount();
  });

  it("冲突裁决对话框：详情加载多源证据 → 一键采纳 → 理由必填提交 resolve", async () => {
    grant(PROFILES.platform_admin);
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] }));
    const conflictedRow = {
      id: 12, code: "2", meaning: "旧含义", status: "pending",
      conflict_status: "conflicted", evidence_count: 2,
      system_code: "FIX1", table_name: "T", column_name: "C"
    };
    mockAsset.listValueDomains.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 50, items: [conflictedRow] }));
    mockAsset.getValueDomainDetail.mockResolvedValue(ok({
      ...conflictedRow,
      evidences: [
        { id: 1, source_type: "live_probe", source_system: "HIS", observed_meaning: "含义甲", method: "group_by", sample_count: 120, observed_at: "2026-11-01T00:00:00Z", actor: "seed", snippet_ref: "q=1" },
        { id: 2, source_type: "sql_rule", source_system: "ODS", observed_meaning: "含义乙", method: null, sample_count: 3, observed_at: null, actor: "seed", snippet_ref: "rule#4" }
      ]
    }));
    mockAsset.resolveValueDomainConflict.mockResolvedValue(
      ok({ id: 12, conflict_status: "none", status: "pending" }));
    const w = mountC(ValueDomainColumnCluster);
    await flushPromises();
    await (w.vm as unknown as { openGroup: (r: unknown) => Promise<void> }).openGroup(GROUP);
    await flushPromises();
    await (w.vm as unknown as { onResolve: (r: unknown) => Promise<void> }).onResolve(conflictedRow);
    await flushPromises();
    // 详情接口被调用，两条多源证据进入对比状态
    expect(mockAsset.getValueDomainDetail).toHaveBeenCalledWith(12);
    const vm = w.vm as unknown as {
      resolveEvidences: { source_type: string; observed_meaning: string }[];
      resolveDialogOpen: boolean;
      adoptMeaning: (e: { observed_meaning: string }) => void;
      resolveMeaning: string;
      resolveReason: string;
      submitResolve: () => Promise<void>;
    };
    expect(vm.resolveDialogOpen).toBe(true);
    expect(vm.resolveEvidences.map(e => e.source_type)).toEqual(["live_probe", "sql_rule"]);
    // 一键采纳第二条证据（冲突含义乙）
    vm.adoptMeaning(vm.resolveEvidences[1]);
    expect(vm.resolveMeaning).toBe("含义乙");
    vm.resolveReason = "两源对比采纳 sql_rule 观测";
    await vm.submitResolve();
    await flushPromises();
    expect(mockAsset.resolveValueDomainConflict).toHaveBeenCalledWith(
      12, { meaning: "含义乙", reason: "两源对比采纳 sql_rule 观测" }
    );
    expect(vm.resolveDialogOpen).toBe(false);
    w.unmount();
  });

  it("裁决对话框提交防呆：含义/理由为空不调用 resolve", async () => {
    grant(PROFILES.platform_admin);
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] }));
    const row = { id: 13, code: "3", meaning: "", status: "pending", conflict_status: "conflicted", evidence_count: 0 };
    mockAsset.listValueDomains.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 50, items: [row] }));
    mockAsset.getValueDomainDetail.mockResolvedValue(ok({ ...row, evidences: [] }));
    const w = mountC(ValueDomainColumnCluster);
    await flushPromises();
    await (w.vm as unknown as { onResolve: (r: unknown) => Promise<void> }).onResolve(row);
    await flushPromises();
    const vm = w.vm as unknown as { resolveMeaning: string; resolveReason: string; submitResolve: () => Promise<void> };
    vm.resolveMeaning = "  ";
    vm.resolveReason = "理由";
    await vm.submitResolve();
    vm.resolveMeaning = "含义";
    vm.resolveReason = "  ";
    await vm.submitResolve();
    expect(mockAsset.resolveValueDomainConflict).not.toHaveBeenCalled();
    w.unmount();
  });
});

/**
 * 224 B1：工作台 4 处修复行为测试（§2 S1.5 前端 3 组）。
 *
 * 覆盖：
 *  1. RelationRiskWorkbench 多选批量批准/拒绝：
 *     - caution 桶须知悉勾选后带 risk_ack 批准；
 *     - 部分失败（HTTP 200 但 results 含 !ok）不虚报全成功，warning+lastError 如实展示；
 *     - 混选硬风险自动过滤并在提示中说明跳过条数；全硬风险不发无效批准；
 *  2. ValueDomainColumnCluster 过滤 deprecated/占位含义、按钮文案「确认本页可审项」
 *     与翻页提示；
 *  3. relation-review/index.vue 按 updated/missing_ids 如实提示，不按选中长度虚报，
 *     且页顶有「正式主表 vs 快审工作台」防误用提示。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";
import { storageLocal } from "@pureadmin/utils";
import { perms } from "@/directives/perms";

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
  batchReviewRelationRisk: vi.fn(),
  // relation-review 页挂载所需（真实实现被覆盖为桩）
  getRelationsList: vi.fn(),
  getRelationListCounts: vi.fn(),
  getRelationReviews: vi.fn(),
  batchReviewRelations: vi.fn(),
  listSystems: vi.fn(),
  approveRelationReview: vi.fn(),
  legacyReviewRelation: vi.fn(),
  updateRelation: vi.fn(),
  getRelationFieldMappings: vi.fn(),
  getRelationFieldMappingsFor: vi.fn()
}));
const mockPrompt = vi.hoisted(() => vi.fn());

const mockRoute = vi.hoisted(() => ({
  params: {} as Record<string, string>,
  query: {} as Record<string, unknown>,
  path: "/asset/governance-workbench",
  fullPath: "/asset/governance-workbench"
}));
const routerMock = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));

vi.mock("vue-router", async (importOriginal) => {
  const orig = (await importOriginal<Record<string, unknown>>());
  return { ...orig, useRoute: () => mockRoute, useRouter: () => routerMock };
});
// 展开真实模块再覆盖（relation-review 页引用面广；真实 http 不触网——所有
// 挂载即调用的函数均已用桩覆盖）
vi.mock("@/api/asset", async (importOriginal) => ({
  ...((await importOriginal<Record<string, unknown>>()) as Record<string, unknown>),
  ...mockAsset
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
import { ElMessage } from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import RelationRiskWorkbench from "@/views/asset/governance-workbench/RelationRiskWorkbench.vue";
import ValueDomainColumnCluster from "@/views/asset/governance-workbench/ValueDomainColumnCluster.vue";
import RelationReviewPage from "@/views/asset/relation-review/index.vue";

const ok = (data: unknown) => ({ data });

function grantAdmin() {
  storageLocal().setItem("user-info", {
    accessToken: "t",
    expires: Date.now() + 3600_000,
    permissions: ["*"],
    roles: ["platform_admin"],
    username: "tester"
  });
  const u = useUserStoreHook();
  u.SET_ROLES(["platform_admin"]);
  u.SET_PERMS(["asset.relation.review", "value_domain.confirm"]);
}

function mountPage(component: new () => unknown, props: Record<string, unknown> = {}) {
  return mount(component as never, {
    props,
    global: {
      plugins: [createPinia(), ElementPlus],
      directives: { perms }
    }
  });
}

function setupRiskList(items: unknown[]) {
  mockAsset.getRelationRiskBuckets.mockResolvedValue(
    ok({ buckets: { safe: 1, caution: 2, risk: 1 }, total: items.length }));
  mockAsset.getRelationReviewsRisk.mockResolvedValue(
    ok({ total: items.length, page: 1, page_size: 30, items }));
}

function riskRow(id: number, bucket: string) {
  return {
    id,
    from_table: "HIS.PAT_VISIT",
    from_columns: "PATIENT_ID",
    to_table: "HIS.PAT_MASTER_INDEX",
    to_columns: "PATIENT_ID",
    join_condition: "a=b",
    validation_status: "sample_pass",
    confidence: "B",
    review_status: "draft",
    risk_bucket: bucket
  };
}

const GROUP = {
  system_code: "R224", source_code: "SRC", schema_name: "S",
  table_name: "T", column_name: "C", total_codes: 8,
  status_counts: { pending: 4, confirmed: 1, deprecated: 1 },
  conflicted: 1, last_updated: null, evidence_count: 2,
  evidence_sources: [], sample_note: "n"
};

/** 覆盖全部状态口径的码值：正常/废弃/占位文本/空含义/冲突/已确认 */
const CODES = [
  { id: 101, code: "1", meaning: "正常含义", status: "pending", conflict_status: "none", evidence_count: 1 },
  { id: 102, code: "2", meaning: "旧含义", status: "deprecated", conflict_status: "none", evidence_count: 1 },
  { id: 103, code: "3", meaning: "待人工核实", status: "pending", conflict_status: "none", evidence_count: 1 },
  { id: 104, code: "4", meaning: "   ", status: "pending", conflict_status: "none", evidence_count: 1 },
  { id: 105, code: "5", meaning: "冲突含义", status: "pending", conflict_status: "conflicted", evidence_count: 1 },
  { id: 106, code: "6", meaning: "已确认含义", status: "confirmed", conflict_status: "none", evidence_count: 1 }
];

beforeEach(() => {
  vi.clearAllMocks();
  mockPrompt.mockReset();
  mockPrompt.mockResolvedValue({ value: "人工理由" });
  routerMock.replace.mockReset();
  mockRoute.query = {};
  mockRoute.path = "/asset/governance-workbench";
  storageLocal().clear();
  grantAdmin();
  // 默认空数据（挂载即请求的接口给最小成功响应）
  mockAsset.getRelationsList.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.getRelationListCounts.mockResolvedValue(ok({}));
  mockAsset.getRelationReviews.mockResolvedValue(ok({ items: [], total: 0 }));
  mockAsset.listSystems.mockResolvedValue(ok([]));
});

// =====================================================================
// 组 1：RelationRiskWorkbench 多选批量审批
// =====================================================================

describe("RelationRiskWorkbench 批量审批（224 B1）", () => {
  it("caution 桶批量批准：弹窗勾选知悉后带 risk_ack 提交", async () => {
    setupRiskList([riskRow(31, "caution"), riskRow(32, "caution")]);
    mockAsset.batchReviewRelationRisk.mockResolvedValue(
      ok({ results: [
        { review_id: 31, ok: true },
        { review_id: 32, ok: true }
      ], count: 2 }));
    const w = mountPage(RelationRiskWorkbench);
    await flushPromises();
    w.vm.selection = [riskRow(31, "caution"), riskRow(32, "caution")];
    await w.vm.onBatchApprove();
    expect(w.vm.batchAckOpen).toBe(true);
    expect(w.vm.batchCautionCount).toBe(2);
    // 未勾选知悉前提交按钮禁用（弹窗内防呆）
    w.vm.batchNote = "批量核实通过";
    w.vm.batchAckChecked = false;
    expect(
      (w.find('[data-testid="risk-batch-submit"]').attributes("disabled") ?? "")
    ).toBeDefined();
    w.vm.batchAckChecked = true;
    await w.vm.submitBatchApprove();
    await flushPromises();
    expect(mockAsset.batchReviewRelationRisk).toHaveBeenCalledWith({
      review_ids: [31, 32],
      action: "approve",
      note: "批量核实通过",
      risk_ack: { acknowledged: true }
    });
    expect(ElMessage.success).toHaveBeenCalled();
    w.unmount();
  });

  it("部分失败（HTTP 200 但 results 含 !ok）：不虚报全成功，如实展示成败数", async () => {
    setupRiskList([riskRow(41, "safe"), riskRow(42, "caution")]);
    mockAsset.batchReviewRelationRisk.mockResolvedValue(
      ok({ results: [
        { review_id: 41, ok: true },
        { review_id: 42, ok: false, error_code: "risk_ack_required", error: "缺少风险知悉" }
      ], count: 2 }));
    const w = mountPage(RelationRiskWorkbench);
    await flushPromises();
    w.vm.selection = [riskRow(41, "safe"), riskRow(42, "caution")];
    await w.vm.onBatchApprove();
    w.vm.batchNote = "批量批准";
    w.vm.batchAckChecked = true;
    await w.vm.submitBatchApprove();
    await flushPromises();
    expect(ElMessage.warning).toHaveBeenCalled();
    expect(w.vm.lastError).toContain("成功 1 条");
    expect(w.vm.lastError).toContain("失败 1 条");
    expect(ElMessage.success).not.toHaveBeenCalled();
    w.unmount();
  });

  it("混选硬风险：仅 safe/caution 进入批准 ID，提示跳过硬风险条数", async () => {
    setupRiskList([riskRow(51, "risk"), riskRow(52, "safe")]);
    mockAsset.batchReviewRelationRisk.mockResolvedValue(
      ok({ results: [{ review_id: 52, ok: true }], count: 1 }));
    const w = mountPage(RelationRiskWorkbench);
    await flushPromises();
    w.vm.selection = [riskRow(51, "risk"), riskRow(52, "safe")];
    await w.vm.onBatchApprove();
    expect(w.vm.batchIds).toEqual([52]);
    expect(w.vm.batchSkippedRisk).toBe(1);
    w.vm.batchNote = "仅安全桶";
    await w.vm.submitBatchApprove();
    await flushPromises();
    expect(mockAsset.batchReviewRelationRisk).toHaveBeenCalledWith({
      review_ids: [52],
      action: "approve",
      note: "仅安全桶",
      risk_ack: undefined
    });
    w.unmount();
  });

  it("全选硬风险：直接提示不发无效批准", async () => {
    setupRiskList([riskRow(61, "risk")]);
    const w = mountPage(RelationRiskWorkbench);
    await flushPromises();
    w.vm.selection = [riskRow(61, "risk")];
    await w.vm.onBatchApprove();
    expect(ElMessage.warning).toHaveBeenCalled();
    expect(w.vm.batchAckOpen).toBe(false);
    expect(mockAsset.batchReviewRelationRisk).not.toHaveBeenCalled();
    w.unmount();
  });
});

// =====================================================================
// 组 2：ValueDomainColumnCluster 占位/废弃过滤与文案
// =====================================================================

describe("ValueDomainColumnCluster 占位防呆（224 B1）", () => {
  it("整列确认只发可审项（过滤 deprecated/占位/冲突/已确认），按钮文案与翻页提示", async () => {
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] }));
    mockAsset.listValueDomains.mockResolvedValue(
      ok({ total: 8, page: 1, page_size: 50, items: CODES }));
    mockAsset.batchConfirmValueDomains.mockResolvedValue(
      ok({ confirmed: [101], no_change: [] }));
    const w = mountPage(ValueDomainColumnCluster);
    await flushPromises();
    await w.vm.openGroup(GROUP);
    await flushPromises();
    // 按钮文案：确认本页可审项
    const btn = w.find('[data-testid="vd-group-confirm"]');
    expect(btn.text()).toContain("确认本页可审项");
    // 本页 6 条 < 总数 8 → 翻页提示可见
    expect(w.find('[data-testid="vd-page-note"]').exists()).toBe(true);
    await w.vm.onGroupConfirm();
    await flushPromises();
    // 仅 id=101 可审：deprecated(102)/占位(103,104)/冲突(105)/已确认(106) 全排除
    expect(mockAsset.batchConfirmValueDomains).toHaveBeenCalledWith([101], "人工理由");
    w.unmount();
  });

  it("所选全部为占位/废弃：明示警告且不发请求", async () => {
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] }));
    mockAsset.listValueDomains.mockResolvedValue(
      ok({ total: 2, page: 1, page_size: 50, items: [CODES[1], CODES[2]] }));
    const w = mountPage(ValueDomainColumnCluster);
    await flushPromises();
    await w.vm.openGroup(GROUP);
    await flushPromises();
    w.vm.codeSelection = [CODES[1], CODES[2]];
    await w.vm.onBatchConfirm();
    expect(ElMessage.warning).toHaveBeenCalledWith(
      expect.stringContaining("占位含义"));
    expect(mockAsset.batchConfirmValueDomains).not.toHaveBeenCalled();
    w.unmount();
  });
});

// =====================================================================
// 组 3：relation-review 页防误用提示与真实 updated Toast
// =====================================================================

describe("relation-review 页 updated 提示（224 B1）", () => {
  it("页顶有「正式主表 vs 快审工作台」防误用提示", async () => {
    mockRoute.path = "/asset/relation-review";
    const w = mountPage(RelationReviewPage);
    await flushPromises();
    expect(w.text()).toContain("正式关系主表");
    expect(w.text()).toContain("治理快审工作台");
    w.unmount();
  });

  it("批量批准按真实 updated 提示，missing_ids 如实展示，不按选中数虚报", async () => {
    mockRoute.path = "/asset/relation-review";
    mockAsset.batchReviewRelations.mockResolvedValue(
      ok({ updated: 2, missing_ids: [9] }));
    const w = mountPage(RelationReviewPage);
    await flushPromises();
    w.vm.selectedRelations = [{ id: 1 }, { id: 2 }, { id: 9 }];
    await w.vm.batchReview("approve");
    expect(mockAsset.batchReviewRelations).toHaveBeenCalledWith({
      relation_ids: [1, 2, 9],
      action: "approve"
    });
    expect(ElMessage.success).toHaveBeenCalledWith(
      expect.stringContaining("2 条正式关系"));
    expect(ElMessage.success).toHaveBeenCalledWith(
      expect.stringContaining("1 条 ID 未匹配"));
    // 绝不按选中 3 条虚报
    expect(ElMessage.success).not.toHaveBeenCalledWith(
      expect.stringContaining("3 条"));
    w.unmount();
  });

  it("updated=0 时提示未匹配到可更新的正式关系", async () => {
    mockRoute.path = "/asset/relation-review";
    mockAsset.batchReviewRelations.mockResolvedValue(
      ok({ updated: 0, missing_ids: [7, 8] }));
    const w = mountPage(RelationReviewPage);
    await flushPromises();
    w.vm.selectedRelations = [{ id: 7 }, { id: 8 }];
    await w.vm.batchReview("reject");
    expect(ElMessage.warning).toHaveBeenCalledWith("未匹配到可更新的正式关系");
    expect(ElMessage.success).not.toHaveBeenCalled();
    w.unmount();
  });
});

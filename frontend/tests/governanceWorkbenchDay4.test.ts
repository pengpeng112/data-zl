/**
 * PKG-DAY4-PRO S5：治理快审工作台三组件行为测试（≥9 项）。
 * 覆盖：分类分页/KPI/选择清理/批提案参数/自审排除/批失败保留原因；
 * 值域分组计数不放大/抽屉冲突不可选/409 冲突 id 展示；
 * 关系三桶过滤/risk 禁批/risk_ack 知悉重试流。
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import "./helpers/memoryLocalStorage";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia } from "pinia";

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
  rejectRelationReview: vi.fn()
}));
const mockPrompt = vi.hoisted(() => vi.fn());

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
  rejectRelationReview: mockAsset.rejectRelationReview
}));
vi.mock("@/store/modules/user", () => ({
  useUserStore: () => ({ username: "alice" })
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
import ClassificationSmartWorkbench from "@/views/asset/governance-workbench/ClassificationSmartWorkbench.vue";
import ValueDomainColumnCluster from "@/views/asset/governance-workbench/ValueDomainColumnCluster.vue";
import RelationRiskWorkbench from "@/views/asset/governance-workbench/RelationRiskWorkbench.vue";

const ok = (data: unknown) => ({ data });

function mountPage(component: new () => unknown) {
  return mount(component as never, {
    global: {
      plugins: [createPinia(), ElementPlus],
      directives: { perms: {} }
    }
  });
}

const SUMMARY = {
  current_effective_objects: 12,
  confirmed: 3,
  pending_approval: 2,
  rule_matched_candidates: 5,
  undecided_candidates: 4,
  unknown_candidates: 3,
  by_protection_level: {},
  by_source: {},
  by_match_mode: {},
  dimensions_note: ""
};

function clsRow(o: Record<string, unknown> = {}) {
  return {
    id: 1,
    object_type: "table",
    object_ref: "table:TEG:001",
    version: 1,
    status: "active",
    label_source: "candidate",
    protection_level: "P3",
    labels: { protection_level: "P3" },
    classified_by: "bob",
    evidence: null,
    retention_until: null,
    created_at: "2026-11-16T00:00:00Z",
    match_mode: "rule_matched",
    proposal_hash: null,
    ...o
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockPrompt.mockReset();
  mockPrompt.mockResolvedValue({ value: "人工复核理由" });
});

describe("ClassificationSmartWorkbench", () => {
  it("加载渲染分页信封与 KPI 五卡（规则命中/未决/证据不足同口径）", async () => {
    mockDs.listClassificationsPaged.mockResolvedValue(
      ok({ items: [clsRow()], total: 100, limit: 20, offset: 0 })
    );
    mockDs.getClassificationSummary.mockResolvedValue(ok(SUMMARY));
    const w = mountPage(ClassificationSmartWorkbench);
    await flushPromises();
    expect(mockDs.listClassificationsPaged).toHaveBeenCalledWith(
      expect.objectContaining({ limit: 20, offset: 0 })
    );
    expect((w.find('[data-testid="kpi-rule_matched"]').text())).toBe("5");
    expect(w.find('[data-testid="kpi-unknown"]').text()).toBe("3");
    expect(w.find('[data-testid="cls-sel-info"]').text()).toContain("已选 0 项");
    w.unmount();
  });

  it("改筛选明确清空选择（版本快照漂移防护）", async () => {
    mockDs.listClassificationsPaged.mockResolvedValue(
      ok({ items: [clsRow()], total: 1, limit: 20, offset: 0 })
    );
    mockDs.getClassificationSummary.mockResolvedValue(ok(SUMMARY));
    const w = mountPage(ClassificationSmartWorkbench);
    await flushPromises();
    w.vm.selected = [clsRow()];
    await w.find('[data-testid="cls-keyword"]').setValue("TEG");
    w.vm.applyFilter();
    await flushPromises();
    expect(w.vm.selected).toEqual([]);
    w.unmount();
  });

  it("批量转正提案携带双版本快照与理由，成功后刷新 summary", async () => {
    mockDs.listClassificationsPaged.mockResolvedValue(
      ok({ items: [], total: 0, limit: 20, offset: 0 })
    );
    mockDs.getClassificationSummary.mockResolvedValue(ok(SUMMARY));
    mockDs.batchProposeClassifications.mockResolvedValue(
      ok({ proposed: 1, policy: "all_or_nothing", force_review: true, items: [] })
    );
    const w = mountPage(ClassificationSmartWorkbench);
    await flushPromises();
    const cand = clsRow({ id: 7, version: 3 });
    w.vm.selected = [cand];
    await w.vm.onBatchPropose();
    await flushPromises();
    expect(mockDs.batchProposeClassifications).toHaveBeenCalledWith([
      expect.objectContaining({
        candidate_id: 7,
        expected_active_version: 3,
        expected_candidate_version: 3,
        reason: "人工复核理由"
      })
    ]);
    expect(mockDs.getClassificationSummary).toHaveBeenCalledTimes(2); // 初次+成功后刷新
    w.unmount();
  });

  it("本人提案行不可选（职责分离：待我审批排除本人）", async () => {
    const w = mountPage(ClassificationSmartWorkbench);
    const own = clsRow({ status: "pending_approval", label_source: "manual", classified_by: "alice", proposal_hash: "h" });
    const other = clsRow({ id: 2, status: "pending_approval", label_source: "manual", classified_by: "bob", proposal_hash: "h" });
    expect(w.vm.rowSelectable(own)).toBe(false);
    expect(w.vm.rowSelectable(other)).toBe(true);
    w.vm.selected = [own, other];
    expect(w.vm.reviewSelection.map((r: { id: number }) => r.id)).toEqual([2]);
    w.unmount();
  });

  it("批审批 409 整批失败时保留筛选与条目原因（不假成功）", async () => {
    mockDs.listClassificationsPaged.mockResolvedValue(
      ok({ items: [], total: 0, limit: 20, offset: 0 })
    );
    mockDs.getClassificationSummary.mockResolvedValue(ok(SUMMARY));
    const err = Object.assign(new Error("409"), {
      response: { data: { detail: { message: "校验失败", items: [{ error: "提案 hash 失效（内容已变动）" }] } } }
    });
    mockDs.batchReviewClassifications.mockRejectedValue(err);
    const w = mountPage(ClassificationSmartWorkbench);
    await flushPromises();
    w.vm.filters.keyword = "TEG";
    w.vm.selected = [
      clsRow({ id: 9, status: "pending_approval", label_source: "manual", proposal_hash: "h" })
    ];
    await w.vm.onBatchReview("approve");
    await flushPromises();
    const errBox = w.find('[data-testid="cls-error"]');
    expect(errBox.exists()).toBe(true);
    expect(errBox.text()).toContain("hash 失效");
    expect(w.vm.filters.keyword).toBe("TEG"); // 筛选保留
    w.unmount();
  });
});

describe("ValueDomainColumnCluster", () => {
  const GROUP = {
    system_code: "SYS4",
    source_code: "SRC4",
    schema_name: "S4",
    table_name: "T4",
    column_name: "C4",
    total_codes: 3,
    status_counts: { pending: 2, confirmed: 1, deprecated: 0 },
    conflicted: 1,
    last_updated: "2026-11-16T00:00:00Z",
    evidence_count: 4,
    evidence_sources: [
      { source_type: "live_probe", evidence_count: 3, sample_count_cumulative: 150, last_observed_at: null }
    ],
    sample_note: "累计口径"
  };

  it("分组渲染：主表计数不被证据行放大，累计口径展示", async () => {
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] })
    );
    const w = mountPage(ValueDomainColumnCluster);
    await flushPromises();
    const text = w.text();
    expect(text).toContain("3"); // total_codes
    expect(text).toContain("live_probe×3（累计150）");
    expect(text).not.toContain("×4（累计"); // 证据计数没有顶替码值计数
    w.unmount();
  });

  it("抽屉：冲突码值不可勾选且提示先裁决，409 展示冲突 id", async () => {
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 1, page: 1, page_size: 20, items: [GROUP] })
    );
    mockAsset.listValueDomains.mockResolvedValue(
      ok({
        total: 2,
        page: 1,
        page_size: 50,
        items: [
          { id: 11, code: "1", meaning: "含义1", status: "pending", conflict_status: "none", evidence_count: 1 },
          { id: 12, code: "2", meaning: "含义2", status: "pending", conflict_status: "conflicted", evidence_count: 2 }
        ]
      })
    );
    const err = Object.assign(new Error("409"), {
      response: { data: { detail: { message: "整批拒绝：存在未裁决冲突", conflicted_ids: [12] } } }
    });
    mockAsset.batchConfirmValueDomains.mockRejectedValue(err);
    const w = mountPage(ValueDomainColumnCluster);
    await flushPromises();
    await w.vm.openGroup(GROUP);
    await flushPromises();
    expect(w.vm.codeSelectable(w.vm.codes[0])).toBe(true);
    expect(w.vm.codeSelectable(w.vm.codes[1])).toBe(false); // 冲突行不可选
    w.vm.codeSelection = [w.vm.codes[0]];
    await w.vm.onBatchConfirm();
    await flushPromises();
    const errBox = w.find('[data-testid="vd-error"]');
    expect(errBox.exists()).toBe(true);
    expect(errBox.text()).toContain("12");
    w.unmount();
  });

  it("裁决后仍需确认步骤：resolve 成功提示不等于已确认（PKG-FIX-1 改为证据对比对话框）", async () => {
    mockAsset.listValueDomainColumnGroups.mockResolvedValue(
      ok({ total: 0, page: 1, page_size: 20, items: [] })
    );
    mockAsset.listValueDomains.mockResolvedValue(
      ok({
        total: 1, page: 1, page_size: 50,
        items: [{ id: 21, code: "9", meaning: "旧含义", status: "pending", conflict_status: "conflicted", evidence_count: 1 }]
      })
    );
    // PKG-FIX-1：列表项不含证据 → 对话框打开时先调详情接口加载多源证据
    mockAsset.getValueDomainDetail.mockResolvedValue(
      ok({
        id: 21, code: "9", meaning: "旧含义", status: "pending",
        conflict_status: "conflicted",
        evidences: [
          { id: 1, source_type: "live_probe", source_system: "HIS", observed_meaning: "裁决含义", method: "group_by", sample_count: 12, observed_at: null, actor: "t", snippet_ref: "q" }
        ]
      })
    );
    mockAsset.resolveValueDomainConflict.mockResolvedValue(ok({}));
    const w = mountPage(ValueDomainColumnCluster);
    await flushPromises();
    await w.vm.openGroup(GROUP);
    await flushPromises();
    await w.vm.onResolve(w.vm.codes[0]);
    await flushPromises();
    expect(mockAsset.getValueDomainDetail).toHaveBeenCalledWith(21);
    expect(w.vm.resolveDialogOpen).toBe(true);
    // 一键采纳证据含义 + 填理由后提交
    w.vm.adoptMeaning(w.vm.resolveEvidences[0]);
    w.vm.resolveReason = "以词典为准";
    await w.vm.submitResolve();
    await flushPromises();
    expect(mockAsset.resolveValueDomainConflict).toHaveBeenCalledWith(21, {
      meaning: "裁决含义",
      reason: "以词典为准"
    });
    expect(w.vm.codes[0].conflict_status).toBe("conflicted"); // 未重新确认前仍冲突显示
    w.unmount();
  });
});

describe("RelationRiskWorkbench", () => {
  const STATS = {
    buckets: { safe: 3, caution: 2, risk: 1 },
    total: 6,
    by_review_status: {},
    priority: "risk>caution>safe",
    note: ""
  };
  const ROW = {
    id: 31,
    from_table: "HIS.LAB_TEST_MASTER",
    from_columns: "PATIENT_ID",
    to_table: "HIS.PAT_VISIT",
    to_columns: "PATIENT_ID",
    join_condition: "x=y",
    validation_status: "not_tested",
    confidence: "A",
    review_status: "draft",
    risk_bucket: "caution"
  };

  function setupRisk(listItems = [ROW]) {
    mockAsset.getRelationRiskBuckets.mockResolvedValue(ok(STATS));
    mockAsset.getRelationReviewsRisk.mockResolvedValue(
      ok({ total: listItems.length, page: 1, page_size: 30, items: listItems })
    );
  }

  it("三桶统计渲染，点击桶过滤（分页前 bucket 参数）", async () => {
    setupRisk();
    const w = mountPage(RelationRiskWorkbench);
    await flushPromises();
    expect(w.find('[data-testid="bucket-risk"]').text()).toContain("1");
    expect(w.find('[data-testid="bucket-safe"]').text()).toContain("3");
    await w.find('[data-testid="bucket-risk"]').trigger("click");
    await flushPromises();
    expect(mockAsset.getRelationReviewsRisk).toHaveBeenLastCalledWith(
      expect.objectContaining({ bucket: "risk" })
    );
    w.unmount();
  });

  it("risk 桶行批准按钮禁用（防误转正）", async () => {
    setupRisk([{ ...ROW, risk_bucket: "risk" }]);
    const w = mountPage(RelationRiskWorkbench);
    await flushPromises();
    const btn = w.find('[data-testid="risk-approve-31"]');
    expect(btn.exists()).toBe(true);
    expect(btn.attributes("disabled")).toBeDefined();
    w.unmount();
  });

  it("risk_ack_required：知悉对话框勾选后带 acknowledged 重试，formal 不提升", async () => {
    setupRisk();
    const ackErr = Object.assign(new Error("400"), {
      response: { data: { detail: { error_code: "risk_ack_required", risk_warnings: [{ code: "zero_sample", detail: "零样本", evidence: "x" }] } } }
    });
    mockAsset.approveRelationReviewRisk
      .mockRejectedValueOnce(ackErr)
      .mockResolvedValueOnce(
        ok({ ok: true, action: "created_candidate", relation_layer: "candidate", risk_bucket: "caution" })
      );
    const w = mountPage(RelationRiskWorkbench);
    await flushPromises();
    await w.vm.onApprove(ROW as never);
    await flushPromises();
    // el-dialog teleport 到 body：断言组件状态而非 DOM 查找
    expect(w.vm.ackOpen).toBe(true);
    expect(w.vm.ackWarnings[0].code).toBe("zero_sample");
    w.vm.ackChecked = true;
    await w.vm.submitAckApprove();
    await flushPromises();
    expect(mockAsset.approveRelationReviewRisk).toHaveBeenLastCalledWith(31, {
      note: "人工复核理由",
      risk_ack: { acknowledged: true }
    });
    expect(w.vm.ackOpen).toBe(false);
    w.unmount();
  });
});

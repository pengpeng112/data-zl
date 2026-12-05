<template>
  <div class="cls-workbench" data-testid="cls-workbench">
    <div class="kpi-row">
      <div
        v-for="card in kpiCards"
        :key="card.key"
        class="kpi"
        :class="{ active: kpiFilter === card.key }"
        @click="applyKpiFilter(card.key)"
      >
        <div class="kpi-num" :data-testid="`kpi-${card.key}`">{{ card.value }}</div>
        <div class="kpi-label">{{ card.label }}</div>
      </div>
    </div>

    <div class="filter-row">
      <el-input
        v-model="filters.keyword"
        placeholder="对象键/表/字段关键字"
        clearable
        class="f-item"
        data-testid="cls-keyword"
        @keyup.enter="applyFilter"
      />
      <el-select v-model="filters.object_type" placeholder="对象类型" clearable class="f-item">
        <el-option label="表" value="table" />
        <el-option label="视图" value="view" />
        <el-option label="字段" value="column" />
        <el-option label="数据集版本" value="dataset_version" />
      </el-select>
      <el-select v-model="filters.status" placeholder="状态" clearable class="f-item">
        <el-option label="生效" value="active" />
        <el-option label="待审批" value="pending_approval" />
        <el-option label="已取代" value="superseded" />
        <el-option label="已退役" value="retired" />
      </el-select>
      <el-select v-model="filters.label_source" placeholder="标签来源" clearable class="f-item">
        <el-option label="人工" value="manual" />
        <el-option label="候选" value="candidate" />
        <el-option label="已确认" value="confirmed" />
      </el-select>
      <el-select v-model="filters.protection_level" placeholder="保护级" clearable class="f-item">
        <el-option v-for="lv in ['P1', 'P2', 'P3', 'P4']" :key="lv" :label="lv" :value="lv" />
      </el-select>
      <el-select v-model="filters.match_mode" placeholder="规则命中" clearable class="f-item">
        <el-option label="规则命中" value="rule_matched" />
        <el-option label="未决" value="undecided" />
        <el-option label="证据不足" value="unknown" />
      </el-select>
      <el-button type="primary" @click="applyFilter">筛选</el-button>
      <el-button @click="resetFilter">重置</el-button>
    </div>

    <div class="action-row">
      <span class="sel-info" data-testid="cls-sel-info">已选 {{ selected.length }} 项</span>
      <el-button
        v-perms="'ds.classification.manage'"
        type="primary"
        :disabled="candidateSelection.length === 0"
        data-testid="cls-batch-propose"
        @click="onBatchPropose"
      >
        批量转正提案（独立审批）
      </el-button>
      <el-button
        v-perms="'ds.classification.review'"
        :disabled="reviewSelection.length === 0"
        data-testid="cls-batch-approve"
        @click="onBatchReview('approve')"
      >
        批量通过
      </el-button>
      <el-button
        v-perms="'ds.classification.review'"
        :disabled="reviewSelection.length === 0"
        data-testid="cls-batch-reject"
        @click="onBatchReview('reject')"
      >
        批量拒绝
      </el-button>
    </div>

    <el-table
      v-loading="loading"
      :data="items"
      stripe
      row-key="id"
      @selection-change="onSelectionChange"
    >
      <el-table-column type="selection" width="42" :selectable="rowSelectable" />
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column prop="object_ref" label="对象键" min-width="220" show-overflow-tooltip />
      <el-table-column prop="version" label="版本" width="64" align="center" />
      <el-table-column label="状态" width="110" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="来源" width="108" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="sourceType(row.label_source)">
            {{ sourceLabel(row.label_source) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="protection_level" label="保护级" width="76" align="center" />
      <el-table-column label="规则命中" width="112" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.match_mode" size="small" :type="matchType(row.match_mode)">
            {{ matchLabel(row.match_mode) }}
          </el-tag>
          <span v-else>-</span>
        </template>
      </el-table-column>
      <el-table-column label="提案人" min-width="120" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.classified_by }}
          <el-tag v-if="isOwn(row)" size="small" type="warning" class="own-tag">本人</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="created_at" label="创建时间" width="160" show-overflow-tooltip />
    </el-table>

    <el-pagination
      class="pager"
      layout="total, sizes, prev, pager, next"
      :total="total"
      :current-page="page"
      :page-size="limit"
      :page-sizes="[20, 50, 100]"
      data-testid="cls-pager"
      @current-change="onPageChange"
      @size-change="onSizeChange"
    />

    <el-alert
      v-if="lastError"
      class="err"
      type="error"
      :title="lastError.title"
      :description="lastError.desc"
      show-icon
      :closable="false"
      data-testid="cls-error"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
/** 215 Day5：welcome 治理待办直达（?status= 白名单校验后落地为本页筛选） */
const props = defineProps<{ initialStatus?: string }>();

import { ElMessage, ElMessageBox } from "element-plus";
import { useUserStore } from "@/store/modules/user";
import {
  batchProposeClassifications,
  batchReviewClassifications,
  ClassificationLabels,
  ClassificationPagedItem,
  ClassificationSummary,
  getClassificationSummary,
  listClassificationsPaged
} from "@/api/datasets";

defineOptions({ name: "ClassificationSmartWorkbench" });

const userStore = useUserStore();
const me = computed(() => userStore.username);

const loading = ref(false);
const items = ref<ClassificationPagedItem[]>([]);
const total = ref(0);
const page = ref(1);
const limit = ref(20);
const selected = ref<ClassificationPagedItem[]>([]);
const summary = ref<ClassificationSummary | null>(null);
const kpiFilter = ref("");
const lastError = ref<{ title: string; desc: string } | null>(null);

const filters = reactive({
  keyword: "",
  object_type: "",
  status: "",
  label_source: "",
  protection_level: "",
  match_mode: "" as string
});

const kpiCards = computed(() => [
  { key: "confirmed", label: "已确认", value: summary.value?.confirmed ?? 0 },
  { key: "pending", label: "待审批", value: summary.value?.pending_approval ?? 0 },
  { key: "rule_matched", label: "规则命中候选", value: summary.value?.rule_matched_candidates ?? 0 },
  { key: "undecided", label: "未决候选", value: summary.value?.undecided_candidates ?? 0 },
  { key: "unknown", label: "证据不足候选", value: summary.value?.unknown_candidates ?? 0 }
]);

/** 候选转正可选：当前生效候选；审批可选：待审批提案且非本人（职责分离） */
const candidateSelection = computed(() =>
  selected.value.filter((r) => r.status === "active" && r.label_source === "candidate")
);
const reviewSelection = computed(() =>
  selected.value.filter(
    (r) => r.status === "pending_approval" && !isOwn(r) && r.proposal_hash
  )
);

const isOwn = (row: ClassificationPagedItem) => !!me.value && row.classified_by === me.value;
const rowSelectable = (row: ClassificationPagedItem) =>
  (row.status === "active" && row.label_source === "candidate") ||
  (row.status === "pending_approval" && !isOwn(row) && !!row.proposal_hash);

function statusLabel(s: string) {
  return { active: "生效", pending_approval: "待审批", superseded: "已取代", retired: "已退役" }[s] || s;
}
function statusType(s: string): "success" | "warning" | "info" {
  return ({ active: "success", pending_approval: "warning", superseded: "info", retired: "info" } as Record<string, "success" | "warning" | "info">)[s] || "info";
}
function sourceLabel(s: string) {
  return { manual: "人工", candidate: "候选", confirmed: "已确认" }[s] || s;
}
function sourceType(s: string): "success" | "warning" | "info" {
  return ({ manual: "info", candidate: "warning", confirmed: "success" } as Record<string, "success" | "warning" | "info">)[s] || "info";
}
function matchLabel(m: string) {
  return { rule_matched: "规则命中", undecided: "未决", unknown: "证据不足" }[m] || m;
}
function matchType(m: string): "success" | "warning" | "info" {
  return ({ rule_matched: "success", undecided: "warning", unknown: "info" } as Record<string, "success" | "warning" | "info">)[m] || "info";
}

/**
 * PKG-FIX-1（P1-03 竞态根治第二层）：递增请求序号守卫——
 * 慢的全量请求晚到时序号已过期，直接丢弃，绝不覆盖新筛选结果。
 */
let loadSeq = 0;
async function load() {
  const seq = ++loadSeq;
  loading.value = true;
  lastError.value = null;
  try {
    const params: Record<string, unknown> = {
      limit: limit.value,
      offset: (page.value - 1) * limit.value
    };
    for (const [k, v] of Object.entries(filters)) {
      if (v !== "" && v !== null && v !== undefined) params[k] = v;
    }
    if (kpiFilter.value === "pending") params.status = "pending_approval";
    if (["rule_matched", "undecided", "unknown"].includes(kpiFilter.value)) {
      params.match_mode = kpiFilter.value;
      params.label_source = params.label_source || "candidate";
      params.status = params.status || "active";
    }
    if (kpiFilter.value === "confirmed") {
      params.label_source = "confirmed";
      params.status = "active";
    }
    const [listRes, sumRes] = await Promise.all([
      listClassificationsPaged(params as never),
      getClassificationSummary()
    ]);
    if (seq !== loadSeq) return;
    items.value = listRes.data.items;
    total.value = listRes.data.total;
    summary.value = sumRes.data;
  } catch (e) {
    if (seq !== loadSeq) return;
    lastError.value = { title: "加载失败", desc: String(e) };
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

/** 改筛选/翻页即清空选择（版本快照可能已漂移，选择必须基于当前页） */
function clearSelection() {
  selected.value = [];
}
function applyFilter() {
  page.value = 1;
  clearSelection();
  load();
}
function applyKpiFilter(key: string) {
  kpiFilter.value = kpiFilter.value === key ? "" : key;
  applyFilter();
}
function resetFilter() {
  filters.keyword = "";
  filters.object_type = "";
  filters.status = "";
  filters.label_source = "";
  filters.protection_level = "";
  filters.match_mode = "";
  kpiFilter.value = "";
  applyFilter();
}
function onPageChange(p: number) {
  page.value = p;
  clearSelection();
  load();
}
function onSizeChange(s: number) {
  limit.value = s;
  page.value = 1;
  clearSelection();
  load();
}
function onSelectionChange(rows: ClassificationPagedItem[]) {
  selected.value = rows;
}

async function onBatchPropose() {
  const rows = candidateSelection.value;
  const { value: reason } = await ElMessageBox.prompt(
    `将对 ${rows.length} 个候选创建独立审批提案（pending_approval），不原地转正。请填写人工确认理由：`,
    "批量转正提案",
    { confirmButtonText: "提交提案", cancelButtonText: "取消", inputPlaceholder: "必填理由" }
  ).catch(() => ({ value: "" }));
  if (!reason) return;
  const itemsBody = rows.map((r) => ({
    candidate_id: r.id,
    expected_active_version: r.version,
    expected_candidate_version: r.version,
    labels: r.labels as unknown as ClassificationLabels,
    reason
  }));
  try {
    const res = await batchProposeClassifications(itemsBody);
    ElMessage.success(
      `已提交 ${res.data.proposed} 项独立审批提案（整批原子，force_review）`
    );
    clearSelection();
    await load();
  } catch (e) {
    showError("批量提案失败（整批未写入）", e);
  }
}

async function onBatchReview(decision: "approve" | "reject") {
  const rows = reviewSelection.value;
  const { value: reason } = await ElMessageBox.prompt(
    `将${decision === "approve" ? "通过" : "拒绝"} ${rows.length} 项提案（全批预检+单事务，任一冲突整批失败）。理由：`,
    decision === "approve" ? "批量通过" : "批量拒绝",
    { confirmButtonText: "确认", cancelButtonText: "取消", inputPlaceholder: "必填理由" }
  ).catch(() => ({ value: "" }));
  if (!reason) return;
  const itemsBody = rows.map((r) => ({
    proposal_id: r.id,
    expected_version: r.version,
    proposal_hash: r.proposal_hash as string,
    decision,
    reason
  }));
  try {
    const res = await batchReviewClassifications(itemsBody, reason);
    ElMessage.success(
      `批审批完成：通过 ${res.data.approved} / 拒绝 ${res.data.rejected}（all_or_nothing）`
    );
    clearSelection();
    await load();
  } catch (e) {
    showError("批审批失败（整批未写入）", e);
  }
}

function showError(title: string, e: unknown) {
  const resp = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (resp && typeof resp === "object") {
    const d = resp as { message?: string; items?: { error?: string }[] };
    lastError.value = {
      title,
      desc: `${d.message || ""} ${((d.items || []).map((i) => i.error).join("；")) || ""}`
    };
  } else {
    lastError.value = { title, desc: String(resp || e) };
  }
}

// 215 Day5：直达参数经 props 注入（keep-alive 缓存实例下 onMounted 不再执行，
// 用 immediate watch 保证 setup 时即套用；仅在参数合法且变化时覆盖用户筛选）
let initialApplied = false;
watch(
  () => props.initialStatus,
  (s) => {
    const allowed = ["pending_approval", "active", "confirmed"];
    if (s && allowed.includes(s) && filters.status !== s) {
      filters.status = s;
      initialApplied = true;
      load();
    }
  },
  { immediate: true }
);
onMounted(() => {
  if (!initialApplied) load();
});
</script>

<style scoped>
.cls-workbench .kpi-row {
  display: flex;
  gap: 10px;
  margin-bottom: 10px;
  flex-wrap: wrap;
}
.cls-workbench .kpi {
  min-width: 118px;
  padding: 8px 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  cursor: pointer;
  text-align: center;
}
.cls-workbench .kpi.active {
  border-color: var(--el-color-primary);
}
.cls-workbench .kpi-num {
  font-size: 20px;
  font-weight: 600;
}
.cls-workbench .kpi-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.cls-workbench .filter-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.cls-workbench .f-item {
  width: 150px;
}
.cls-workbench .action-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.cls-workbench .sel-info {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.cls-workbench .pager {
  margin-top: 10px;
  justify-content: flex-end;
}
.cls-workbench .err {
  margin-top: 8px;
}
.cls-workbench .own-tag {
  margin-left: 4px;
}
/* PKG-FIX-1（P1-04 视觉）：表格内 Tag 不折行，四字标签（规则命中/证据不足）横向舒展 */
.cls-workbench :deep(.el-tag) {
  white-space: nowrap;
}
</style>

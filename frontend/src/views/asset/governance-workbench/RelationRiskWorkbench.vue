<template>
  <div class="risk-wb" data-testid="risk-wb">
    <RelationRiskBucketBar
      :stats="stats"
      :active="bucket"
      @select="onBucketSelect"
    />
    <el-alert
      class="gap-v"
      type="info"
      :closable="false"
      title="approved（治理审批结果）≠ formal（关系层）≠ verified（验证事实）：批准只改治理状态，不提升 formal；confidence A 不自动判 safe。"
    />

    <div class="filter-row">
      <el-select v-model="reviewStatus" class="f-item" data-testid="risk-status" clearable>
        <el-option label="草稿/待审" value="draft" />
        <el-option label="已批准" value="approved" />
        <el-option label="已拒绝" value="rejected" />
      </el-select>
      <el-button type="primary" @click="load">刷新</el-button>
      <!-- 224 B1：批量入口（权限与单条按钮同码；硬风险条目不进批准 ID 列表） -->
      <div class="batch-actions">
        <el-button
          v-perms="'asset.relation.review'"
          type="success"
          :disabled="!selection.length"
          data-testid="risk-batch-approve"
          @click="onBatchApprove"
        >
          批量批准所选
        </el-button>
        <el-button
          v-perms="'asset.relation.review'"
          type="danger"
          :disabled="!selection.length"
          data-testid="risk-batch-reject"
          @click="onBatchReject"
        >
          批量拒绝所选
        </el-button>
      </div>
    </div>

    <el-table ref="tableRef" v-loading="loading" :data="items" stripe row-key="id" @selection-change="onSelectionChange">
      <el-table-column type="selection" width="48" :selectable="isRowSelectable" />
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column label="关系（from → to）" min-width="260">
        <template #default="{ row }">
          <div class="rel-line">
            {{ row.from_table }}（{{ row.from_columns }}）
            <el-icon class="arrow"><ArrowRight /></el-icon>
            {{ row.to_table }}（{{ row.to_columns }}）
          </div>
          <div class="cond">{{ row.join_condition }}</div>
        </template>
      </el-table-column>
      <el-table-column label="风险桶" width="110" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="bucketType(row.risk_bucket)" data-testid="risk-bucket-tag">
            {{ bucketLabel(row.risk_bucket) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="validation_status" label="验证状态" width="110" show-overflow-tooltip />
      <el-table-column prop="confidence" label="置信" width="64" align="center" />
      <el-table-column label="复核状态" width="110" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="row.review_status === 'approved' ? 'success' : 'info'">
            {{ row.review_status || "draft" }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="200" align="center">
        <template #default="{ row }">
          <template v-if="row.review_status !== 'approved'">
            <el-button
              v-perms="'asset.relation.review'"
              size="small"
              type="primary"
              link
              :disabled="row.risk_bucket === 'risk'"
              :data-testid="`risk-approve-${row.id}`"
              @click="onApprove(row)"
            >
              批准
            </el-button>
            <el-button
              v-perms="'asset.relation.review'"
              size="small"
              link
              :data-testid="`risk-reject-${row.id}`"
              @click="onReject(row)"
            >
              拒绝
            </el-button>
          </template>
          <span v-else class="done">已处置</span>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      :current-page="page"
      :page-size="pageSize"
      data-testid="risk-pager"
      @current-change="onPageChange"
    />

    <el-dialog v-model="ackOpen" title="风险知悉确认" width="420px" data-testid="risk-ack-dialog">
      <div class="ack-body">
        <p>该关系带显式风险信号（零样本/仅静态提取/结构化证据未验证）：</p>
        <ul>
          <li v-for="w in ackWarnings" :key="w.code">{{ w.code }}：{{ w.detail }}</li>
        </ul>
        <el-checkbox v-model="ackChecked" data-testid="risk-ack-check">
          我已知悉上述风险，仅作参考批准（formal 不会提升）
        </el-checkbox>
      </div>
      <template #footer>
        <el-button @click="ackOpen = false">取消</el-button>
        <el-button type="primary" :disabled="!ackChecked" data-testid="risk-ack-submit" @click="submitAckApprove">
          确认批准
        </el-button>
      </template>
    </el-dialog>

    <!-- 224 B1：批量批准确认（caution 桶须知悉勾选；硬风险已在进入弹窗前过滤） -->
    <el-dialog v-model="batchAckOpen" title="批量批准确认" width="480px" data-testid="risk-batch-dialog">
      <div class="ack-body">
        <p>将批量批准 {{ batchIds.length }} 条草稿（批准只改治理状态，formal 不提升）。</p>
        <el-alert
          v-if="batchSkippedRisk > 0"
          class="gap-v"
          type="warning"
          :title="`已自动跳过 ${batchSkippedRisk} 条风险桶条目：硬风险禁止直接批准`"
          :closable="false"
        />
        <el-input
          v-model="batchNote"
          type="textarea"
          :rows="2"
          placeholder="批准备注（必填，写入每条复核记录）"
          data-testid="risk-batch-note"
        />
        <el-checkbox v-if="batchCautionCount > 0" v-model="batchAckChecked" data-testid="risk-batch-ack-check">
          已知悉其中 {{ batchCautionCount }} 条含谨慎信号风险（不提升 formal）
        </el-checkbox>
      </div>
      <template #footer>
        <el-button @click="batchAckOpen = false">取消</el-button>
        <el-button
          type="primary"
          :disabled="!batchNote.trim() || (batchCautionCount > 0 && !batchAckChecked)"
          data-testid="risk-batch-submit"
          @click="submitBatchApprove"
        >
          确认批量批准
        </el-button>
      </template>
    </el-dialog>

    <el-alert
      v-if="lastError"
      class="gap-v"
      type="error"
      :title="lastError"
      show-icon
      :closable="false"
      data-testid="risk-error"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
/** 215 Day5：welcome 治理待办直达（?bucket= 白名单校验后落地为本页分桶筛选） */
const props = defineProps<{ initialBucket?: string }>();

import { ElMessage, ElMessageBox } from "element-plus";
import { ArrowRight } from "@element-plus/icons-vue";
import {
  approveRelationReviewRisk,
  batchReviewRelationRisk,
  getRelationRiskBuckets,
  getRelationReviewsRisk,
  RelationRiskBucket,
  RelationRiskStats,
  RelationRiskWarning,
  rejectRelationReview
} from "@/api/asset";
import RelationRiskBucketBar from "./RelationRiskBucketBar.vue";

defineOptions({ name: "RelationRiskWorkbench" });

type ReviewRow = Record<string, unknown> & {
  id: number;
  risk_bucket: RelationRiskBucket;
  review_status?: string;
};

const loading = ref(false);
const stats = ref<RelationRiskStats | null>(null);
const items = ref<ReviewRow[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = 30;
const bucket = ref<RelationRiskBucket | "">("");
const reviewStatus = ref("draft");
const lastError = ref("");

const ackOpen = ref(false);
const ackChecked = ref(false);
const ackRow = ref<ReviewRow | null>(null);
const ackWarnings = ref<RelationRiskWarning[]>([]);
const ackNote = ref("");

/** 224 B1：多选批量审批状态（硬风险不进批准列表；caution 须知悉勾选） */
type BatchResultItem = {
  review_id: number;
  ok: boolean;
  error?: string;
  error_code?: string;
};
const tableRef = ref<{ clearSelection: () => void } | null>(null);
const selection = ref<ReviewRow[]>([]);
const batchAckOpen = ref(false);
const batchAckChecked = ref(false);
const batchNote = ref("");
const batchIds = ref<number[]>([]);
const batchCautionCount = ref(0);
const batchSkippedRisk = ref(0);
const batchBusy = ref(false);

function isRowSelectable(row: ReviewRow) {
  return row.review_status !== "approved";
}
function onSelectionChange(rows: ReviewRow[]) {
  selection.value = rows;
}

/** 如实解析逐项回包：仅全成功才 success；部分/全败用 warning + lastError 显示真实成败。
 * 返回失败文案（可能为 null）——调用方须在 load() 之后落 lastError，避免被刷新清空。 */
function reportBatchOutcome(actionLabel: string, results: BatchResultItem[]): string | null {
  const okCount = results.filter(r => r.ok).length;
  const failItems = results.filter(r => !r.ok);
  if (okCount > 0 && failItems.length === 0) {
    ElMessage.success(`已批量${actionLabel} ${okCount} 条`);
    return null;
  }
  const failText = failItems
    .map(f => `#${f.review_id}：${f.error || f.error_code || "失败"}`)
    .join("；");
  ElMessage.warning(`批量${actionLabel}：成功 ${okCount} 条，失败 ${failItems.length} 条`);
  return `批量${actionLabel}未全部成功（HTTP 200 不代表逐条成功）：成功 ${okCount} 条，失败 ${failItems.length} 条（${failText}）`;
}

async function onBatchApprove() {
  const eligible = selection.value.filter(r => r.review_status !== "approved");
  if (!eligible.length) {
    ElMessage.warning("请先选择待审条目");
    return;
  }
  const skippedRisk = eligible.filter(r => r.risk_bucket === "risk");
  const approvable = eligible.filter(r => r.risk_bucket !== "risk");
  if (!approvable.length) {
    ElMessage.warning("风险桶条目禁止直接批准，请先解除/核实或走拒绝");
    return;
  }
  batchIds.value = approvable.map(r => r.id);
  batchCautionCount.value = approvable.filter(r => r.risk_bucket === "caution").length;
  batchSkippedRisk.value = skippedRisk.length;
  batchNote.value = "";
  batchAckChecked.value = false;
  batchAckOpen.value = true;
}

async function submitBatchApprove() {
  if (batchBusy.value || !batchIds.value.length) return;
  batchBusy.value = true;
  try {
    const res = await batchReviewRelationRisk({
      review_ids: batchIds.value,
      action: "approve",
      note: batchNote.value.trim(),
      risk_ack: batchCautionCount.value > 0 ? { acknowledged: true } : undefined
    });
    const failMsg = reportBatchOutcome("批准", res.data?.results || []);
    batchAckOpen.value = false;
    tableRef.value?.clearSelection();
    await load();
    if (failMsg) lastError.value = failMsg;
  } catch (e) {
    const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    lastError.value = `批量批准失败：${typeof detail === "object" && detail ? JSON.stringify(detail) : String(detail || e)}`;
  } finally {
    batchBusy.value = false;
  }
}

async function onBatchReject() {
  const eligible = selection.value.filter(r => r.review_status !== "approved");
  if (!eligible.length) {
    ElMessage.warning("请先选择待审条目");
    return;
  }
  const { value } = await ElMessageBox.prompt(
    "拒绝理由（必填，将留档到每条复核记录）：",
    "批量拒绝",
    {
      confirmButtonText: "确认拒绝",
      cancelButtonText: "取消",
      inputPlaceholder: "必填理由",
      inputValidator: (v: string) => (v && v.trim() ? true : "拒绝理由必填")
    }
  ).catch(() => ({ value: null as string | null }));
  if (value === null) return;
  const note = value.trim();
  if (!note) {
    ElMessage.warning("拒绝理由必填");
    return;
  }
  try {
    const res = await batchReviewRelationRisk({
      review_ids: eligible.map(r => r.id),
      action: "reject",
      note
    });
    const failMsg = reportBatchOutcome("拒绝", res.data?.results || []);
    tableRef.value?.clearSelection();
    await load();
    if (failMsg) lastError.value = failMsg;
  } catch (e) {
    const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    lastError.value = `批量拒绝失败：${typeof detail === "object" && detail ? JSON.stringify(detail) : String(detail || e)}`;
  }
}

function bucketLabel(b: string) {
  return { safe: "安全", caution: "谨慎", risk: "风险" }[b] || b || "-";
}
function bucketType(b: string): "success" | "warning" | "danger" | "info" {
  return ({ safe: "success", caution: "warning", risk: "danger" } as Record<string, "success" | "warning" | "danger" | "info">)[b] || "info";
}

/**
 * PKG-FIX-1（P1-03 竞态根治第二层）：递增请求序号守卫——
 * 慢请求晚到时序号已过期，直接丢弃，绝不覆盖新筛选结果。
 */
let loadSeq = 0;
async function load() {
  const seq = ++loadSeq;
  loading.value = true;
  lastError.value = "";
  try {
    const [statsRes, listRes] = await Promise.all([
      getRelationRiskBuckets(),
      getRelationReviewsRisk({
        bucket: bucket.value || undefined,
        review_status: reviewStatus.value || undefined,
        page: page.value,
        page_size: pageSize
      })
    ]);
    if (seq !== loadSeq) return;
    stats.value = statsRes.data;
    items.value = listRes.data.items as ReviewRow[];
    total.value = listRes.data.total;
  } catch (e) {
    if (seq !== loadSeq) return;
    lastError.value = `加载失败：${String(e)}`;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

function onBucketSelect(b: RelationRiskBucket | "") {
  bucket.value = bucket.value === b ? "" : b;
  page.value = 1;
  load();
}
function onPageChange(p: number) {
  page.value = p;
  load();
}

/** 批准流：risk 桶禁用；risk_ack_required 时弹风险知悉对话框后带 ack 重试 */
async function onApprove(row: ReviewRow) {
  const { value: note } = await ElMessageBox.prompt("批准备注（风险参考批准必填）：", "批准", {
    confirmButtonText: "提交",
    cancelButtonText: "取消",
    inputPlaceholder: "备注"
  }).catch(() => ({ value: null as string | null }));
  if (note === null) return;
  try {
    await doApprove(row, note, undefined);
  } catch (e) {
    const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    const d = typeof detail === "string" ? (() => { try { return JSON.parse(detail); } catch { return { message: detail }; } })() : detail as { error_code?: string; risk_warnings?: RelationRiskWarning[]; message?: string };
    if (d?.error_code === "risk_ack_required") {
      ackRow.value = row;
      ackWarnings.value = d.risk_warnings || [];
      ackNote.value = note;
      ackChecked.value = false;
      ackOpen.value = true;
    } else {
      lastError.value = `批准失败：${d?.message || String(e)}`;
    }
  }
}

async function doApprove(row: ReviewRow, note: string, riskAck?: { acknowledged: boolean }) {
  const res = await approveRelationReviewRisk(row.id, { note, risk_ack: riskAck });
  const data = res.data as { action?: string; relation_layer?: string; risk_bucket?: string };
  ElMessage.success(
    `已批准（${data.action}；关系层=${data.relation_layer}，formal 不提升）`
  );
  await load();
}

async function submitAckApprove() {
  if (!ackRow.value) return;
  try {
    await doApprove(ackRow.value, ackNote.value || "风险知悉参考批准", {
      acknowledged: true
    });
    ackOpen.value = false;
  } catch (e) {
    lastError.value = `风险批准失败：${String(e)}`;
    ackOpen.value = false;
  }
}

/**
 * PKG-FIX-1（P1-04）：拒绝理由必填校验后真实传给后端
 * （POST /relation-reviews/{id}/reject 的 ReviewActionRequest.note 落库 review_note），
 * 并补齐 try/catch 错误展示，不再静默吞异常。
 */
async function onReject(row: ReviewRow) {
  const { value } = await ElMessageBox.prompt("拒绝理由（必填，将留档到复核记录）：", "拒绝", {
    confirmButtonText: "确认拒绝",
    cancelButtonText: "取消",
    inputPlaceholder: "必填理由",
    inputValidator: (v: string) => (v && v.trim() ? true : "拒绝理由必填")
  }).catch(() => ({ value: null as string | null }));
  if (value === null) return;
  const note = value.trim();
  if (!note) {
    ElMessage.warning("拒绝理由必填");
    return;
  }
  try {
    await rejectRelationReview(row.id, { note });
    ElMessage.success("已拒绝（理由已留档，保留证据）");
    await load();
  } catch (e) {
    const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    lastError.value = `拒绝失败：${String(detail || e)}`;
  }
}

// 215 Day5：直达参数经 props 注入（keep-alive 缓存实例下用 immediate watch）
let initialApplied = false;
watch(
  () => props.initialBucket,
  (b) => {
    const allowed: RelationRiskBucket[] = ["safe", "caution", "risk"];
    if (b && allowed.includes(b as RelationRiskBucket) && bucket.value !== (b as RelationRiskBucket)) {
      bucket.value = b as RelationRiskBucket;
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
.risk-wb .filter-row {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}
.risk-wb .batch-actions {
  margin-left: auto;
}
.risk-wb .f-item {
  width: 160px;
}
.risk-wb .pager {
  margin-top: 10px;
  justify-content: flex-end;
}
.risk-wb .rel-line {
  font-size: 13px;
}
.risk-wb .arrow {
  margin: 0 4px;
  vertical-align: -2px;
}
.risk-wb .cond {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 2px;
}
.risk-wb .done {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.risk-wb .gap-v {
  margin-bottom: 8px;
}
/* PKG-FIX-1（P1-04 视觉）：表格内 Tag 不折行，四字标签（规则命中等）横向舒展 */
.risk-wb :deep(.el-tag) {
  white-space: nowrap;
}
.risk-wb .ack-body {
  font-size: 13px;
}
</style>

<template>
  <div class="vd-cluster" data-testid="vd-cluster">
    <div class="filter-row">
      <el-input
        v-model="filters.keyword"
        placeholder="系统/源/表/字段关键字"
        clearable
        class="f-item"
        data-testid="vd-keyword"
        @keyup.enter="applyFilter"
      />
      <el-select v-model="filters.sort" class="f-item" data-testid="vd-sort">
        <el-option label="冲突优先" value="conflicted_first" />
        <el-option label="待审优先" value="pending_first" />
      </el-select>
      <el-checkbox
        v-model="conflictedOnly"
        class="f-check"
        data-testid="vd-only-conflicted"
        @change="applyFilter"
      >
        仅看含冲突字段
      </el-checkbox>
      <el-button type="primary" @click="applyFilter">筛选</el-button>
      <el-button @click="resetFilter">重置</el-button>
    </div>

    <el-table v-loading="loading" :data="groups" stripe row-key="groupKey">
      <el-table-column prop="system_code" label="系统" width="110" show-overflow-tooltip />
      <el-table-column prop="source_code" label="源" min-width="130" show-overflow-tooltip />
      <el-table-column prop="table_name" label="表" min-width="130" show-overflow-tooltip />
      <el-table-column prop="column_name" label="字段" min-width="120" show-overflow-tooltip />
      <el-table-column label="码值数" width="76" align="center">
        <template #default="{ row }">{{ row.total_codes }}</template>
      </el-table-column>
      <el-table-column label="状态分布" width="200" align="center">
        <template #default="{ row }">
          <el-tag size="small" type="warning">待 {{ row.status_counts.pending }}</el-tag>
          <el-tag size="small" type="success" class="tag-gap">确 {{ row.status_counts.confirmed }}</el-tag>
          <el-tag v-if="row.status_counts.deprecated" size="small" type="info" class="tag-gap">
            废 {{ row.status_counts.deprecated }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="冲突" width="70" align="center">
        <template #default="{ row }">
          <el-badge :value="row.conflicted" :hidden="!row.conflicted" type="danger" />
        </template>
      </el-table-column>
      <el-table-column label="证据（来源×条数）" min-width="180">
        <template #default="{ row }">
          <span v-for="s in row.evidence_sources" :key="s.source_type" class="ev-item">
            {{ s.source_type }}×{{ s.evidence_count }}（累计{{ s.sample_count_cumulative }}）
          </span>
          <span v-if="!row.evidence_sources.length">无</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="130" align="center">
        <template #default="{ row }">
          <el-button size="small" link type="primary" @click="openGroup(row)">查看/确认</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      :current-page="page"
      :page-size="pageSize"
      data-testid="vd-pager"
      @current-change="onPageChange"
    />

    <el-drawer v-model="drawerOpen" size="62%" :title="drawerTitle" data-testid="vd-drawer">
      <template v-if="current">
        <el-alert
          v-if="current.conflicted"
          class="gap-v"
          type="warning"
          :title="`该字段有 ${current.conflicted} 条未裁决冲突：先在冲突行完成证据对比裁决，或取消勾选该项（整批任一冲突即 409 全批回滚）`"
          :closable="false"
          show-icon
        />
        <el-alert
          v-else
          class="gap-v"
          type="info"
          :title="current.sample_note"
          :closable="false"
        />
        <div class="action-row">
          <span data-testid="vd-code-sel">已选 {{ codeSelection.length }} 项</span>
          <el-button
            v-perms="'value_domain.confirm'"
            size="small"
            type="primary"
            :disabled="codeSelection.length === 0"
            data-testid="vd-batch-confirm"
            @click="onBatchConfirm"
          >
            批量确认（{{ codeSelection.length }}）
          </el-button>
          <el-button
            v-perms="'value_domain.confirm'"
            size="small"
            :disabled="!current || confirmableInGroup === 0 || confirmableInGroup > 200"
            data-testid="vd-group-confirm"
            @click="onGroupConfirm"
          >
            确认本页可审项（{{ confirmableInGroup }}/200）
          </el-button>
        </div>
        <!-- 224 B1：明示「本页可审项」边界——整列确认只覆盖当前页，不悄悄扩大范围 -->
        <div v-if="codesTotal > codes.length" class="page-note" data-testid="vd-page-note">
          仅当前页最多 {{ codesPageSize }} 条，其余请翻页后逐页确认。
        </div>
        <el-table
          v-loading="codesLoading"
          :data="codes"
          stripe
          row-key="id"
          @selection-change="onCodeSelection"
        >
          <el-table-column type="selection" width="42" :selectable="codeSelectable" />
          <el-table-column prop="code" label="值码" width="110" show-overflow-tooltip />
          <el-table-column prop="meaning" label="含义" min-width="180" show-overflow-tooltip />
          <el-table-column label="状态" width="108" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'confirmed' ? 'success' : 'warning'">
                {{ row.status === "confirmed" ? "已确认" : row.status === "deprecated" ? "已废弃" : "待确认" }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="冲突" width="108" align="center">
            <template #default="{ row }">
              <template v-if="row.conflict_status === 'conflicted'">
                <el-tag size="small" type="danger">冲突</el-tag>
                <el-button
                  v-perms="'value_domain.confirm'"
                  size="small"
                  link
                  type="primary"
                  data-testid="vd-resolve"
                  @click="onResolve(row)"
                >
                  裁决
                </el-button>
              </template>
              <span v-else>-</span>
            </template>
          </el-table-column>
          <el-table-column prop="evidence_count" label="证据数" width="76" align="center" />
        </el-table>
        <el-pagination
          class="pager"
          layout="total, prev, pager, next"
          :total="codesTotal"
          :current-page="codesPage"
          :page-size="codesPageSize"
          data-testid="vd-codes-pager"
          @current-change="onCodesPage"
        />
      </template>
    </el-drawer>

    <!-- PKG-FIX-1（P1-06 后半）：多源冲突证据可视化对比裁决对话框（替代双重 prompt 盲裁） -->
    <el-dialog
      v-model="resolveDialogOpen"
      title="冲突证据对比裁决"
      width="760px"
      data-testid="vd-resolve-dialog"
    >
      <div v-loading="resolveLoading" class="resolve-body">
        <el-descriptions v-if="resolveRow" :column="3" size="small" border class="gap-v">
          <el-descriptions-item label="字段">
            {{ resolveRow.system_code }} / {{ resolveRow.table_name }} / {{ resolveRow.column_name }}
          </el-descriptions-item>
          <el-descriptions-item label="值码">{{ resolveRow.code }}</el-descriptions-item>
          <el-descriptions-item label="当前记录含义">
            {{ resolveRow.meaning || "（空）" }}
          </el-descriptions-item>
        </el-descriptions>

        <div class="ev-grid">
          <div
            v-for="ev in resolveEvidences"
            :key="ev.id"
            class="ev-card"
            :data-testid="`vd-ev-card-${ev.id}`"
          >
            <div class="ev-head">
              <el-tag size="small">{{ ev.source_type }}</el-tag>
              <span class="ev-src">{{ ev.source_system || "来源系统未登记" }}</span>
              <el-button
                size="small"
                link
                type="primary"
                :data-testid="`vd-ev-adopt-${ev.id}`"
                @click="adoptMeaning(ev)"
              >
                采纳此含义
              </el-button>
            </div>
            <div class="ev-meaning" :data-testid="`vd-ev-meaning-${ev.id}`">
              {{ ev.observed_meaning || "（无观测含义）" }}
            </div>
            <div class="ev-meta">
              采样 {{ ev.sample_count ?? 0 }} · {{ ev.observed_at || "观测时间未知" }} · 出处
              {{ ev.snippet_ref || "无引用" }}<template v-if="ev.method"> · 方法 {{ ev.method }}</template>
            </div>
          </div>
          <el-empty
            v-if="!resolveLoading && !resolveEvidences.length"
            description="该码值暂无证据明细（可手工输入采纳含义）"
            :image-size="60"
          />
        </div>

        <el-alert
          v-if="resolveError"
          class="gap-v"
          type="error"
          :title="resolveError"
          show-icon
          :closable="false"
          data-testid="vd-resolve-error"
        />

        <el-form label-width="115px">
          <el-form-item label="最终采纳含义" required>
            <el-input
              v-model="resolveMeaning"
              data-testid="vd-resolve-meaning"
              placeholder="点击上方证据卡的【采纳此含义】或手工输入"
            />
          </el-form-item>
          <el-form-item label="裁决理由" required>
            <el-input
              v-model="resolveReason"
              type="textarea"
              :rows="2"
              data-testid="vd-resolve-reason"
              placeholder="必填：为何采纳该含义（写入版本链 evidence_ref 留档）"
            />
          </el-form-item>
        </el-form>
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="解除冲突后状态为 pending（待确认）；确认无误后可在码值列表勾选执行批量确认。"
        />
      </div>
      <template #footer>
        <el-button @click="resolveDialogOpen = false">取消</el-button>
        <el-button
          type="primary"
          :disabled="!resolveMeaning.trim() || !resolveReason.trim()"
          data-testid="vd-resolve-submit"
          @click="submitResolve"
        >
          提交裁决（解除冲突）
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
      data-testid="vd-error"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
/** PKG-FIX-1：?conflicted=true 直达时初始开启"仅看含冲突字段"（布尔/字符串容错） */
const props = defineProps<{ initialConflictedOnly?: boolean | string }>();

import { ElMessage, ElMessageBox } from "element-plus";
import {
  batchConfirmValueDomains,
  getValueDomainDetail,
  listValueDomainColumnGroups,
  resolveValueDomainConflict,
  ValueDomainColumnGroup,
  ValueDomainEvidence,
  ValueDomainItem,
  listValueDomains
} from "@/api/asset";

defineOptions({ name: "ValueDomainColumnCluster" });

const loading = ref(false);
const groups = ref<(ValueDomainColumnGroup & { groupKey: string })[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = 20;
const filters = reactive({ keyword: "", sort: "conflicted_first" as string });
const conflictedOnly = ref(false);
const lastError = ref("");

const drawerOpen = ref(false);
const current = ref<ValueDomainColumnGroup | null>(null);
const codesLoading = ref(false);
const codes = ref<ValueDomainItem[]>([]);
const codesTotal = ref(0);
const codesPage = ref(1);
const codesPageSize = 50;
const codeSelection = ref<ValueDomainItem[]>([]);

/** PKG-FIX-1（P1-06 后半）：冲突证据对比裁决对话框状态 */
const resolveDialogOpen = ref(false);
const resolveRow = ref<ValueDomainItem | null>(null);
const resolveEvidences = ref<ValueDomainEvidence[]>([]);
const resolveMeaning = ref("");
const resolveReason = ref("");
const resolveLoading = ref(false);
const resolveError = ref("");

const drawerTitle = computed(() =>
  current.value
    ? `字段值域：${current.value.system_code} / ${current.value.table_name} / ${current.value.column_name}`
    : ""
);
/** 整列确认上限 200；冲突/已废弃/占位含义条目不可确认（须先裁决/补义） */
const confirmableInGroup = computed(
  () =>
    codes.value.filter(
      (c) =>
        c.status !== "confirmed" &&
        c.status !== "deprecated" &&
        c.conflict_status !== "conflicted" &&
        !isPlaceholderMeaning(c.meaning)
    ).length
);
const codeSelectable = (row: ValueDomainItem) =>
  row.conflict_status !== "conflicted" && row.status !== "deprecated";

/**
 * 224 B1：占位含义判定（与后端 governance_workbench_service.is_placeholder_meaning
 * 同口径）——空/纯空白、命中占位前缀或含占位子串的条目整批确认前过滤，
 * 绝不放行为 confirmed。
 * 224 B4a：补 `实测取值` 前缀与 4 个占位子串——库内 2,169 条
 * `实测取值（含义待人工/字典确认）` 类占位行此前仅按前缀拦截漏网。
 * 防误伤：`待激活`/`待修改密码`/`待病案室审核` 等真实业务含义必须返回 false。
 */
const PLACEHOLDER_PREFIXES = ["待人工核实", "待确认", "待补充", "未填写", "待业务确认", "实测取值", "PLACEHOLDER"];
const PLACEHOLDER_SUBSTRINGS = ["含义待人工", "含义待字典", "业务语义待确认", "语义待人工确认"];
function isPlaceholderMeaning(meaning?: string | null): boolean {
  const txt = String(meaning ?? "").trim();
  if (!txt) return true;
  const upper = txt.toUpperCase();
  if (PLACEHOLDER_PREFIXES.some(p => upper.startsWith(p.toUpperCase()))) return true;
  return PLACEHOLDER_SUBSTRINGS.some(s => txt.includes(s));
}

/**
 * PKG-FIX-1（P1-03 竞态根治）：递增请求序号守卫——慢请求晚到即丢弃，
 * 绝不让无参数旧响应覆盖新筛选（含 conflicted_only 切换）结果。
 */
let loadSeq = 0;
async function load() {
  const seq = ++loadSeq;
  loading.value = true;
  lastError.value = "";
  try {
    const res = await listValueDomainColumnGroups({
      keyword: filters.keyword || undefined,
      sort: filters.sort as "conflicted_first" | "pending_first",
      conflicted_only: conflictedOnly.value || undefined,
      page: page.value,
      page_size: pageSize
    });
    if (seq !== loadSeq) return;
    groups.value = res.data.items.map((g) => ({ ...g, groupKey: Object.values(g).join("|") }));
    total.value = res.data.total;
  } catch (e) {
    if (seq !== loadSeq) return;
    lastError.value = `分组加载失败：${String(e)}`;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

function applyFilter() {
  page.value = 1;
  load();
}
function resetFilter() {
  filters.keyword = "";
  filters.sort = "conflicted_first";
  conflictedOnly.value = false;
  applyFilter();
}
function onPageChange(p: number) {
  page.value = p;
  load();
}

async function openGroup(row: ValueDomainColumnGroup) {
  current.value = row;
  drawerOpen.value = true;
  codesPage.value = 1;
  await loadCodes();
}

/** PKG-FIX-1：确认/裁决后分组列表重载，抽屉头部的冲突提示同步换新对象（防陈旧计数） */
function syncCurrentGroup() {
  if (!current.value) return;
  const c = current.value;
  const fresh = groups.value.find(
    g =>
      g.system_code === c.system_code &&
      g.source_code === c.source_code &&
      g.schema_name === c.schema_name &&
      g.table_name === c.table_name &&
      g.column_name === c.column_name
  );
  if (fresh) current.value = fresh;
}

/** 抽屉码值列表同样加序号守卫：快速切换分组时旧响应不落表 */
let codesLoadSeq = 0;
async function loadCodes() {
  if (!current.value) return;
  const seq = ++codesLoadSeq;
  codesLoading.value = true;
  try {
    const res = await listValueDomains({
      system_code: current.value.system_code,
      source_code: current.value.source_code,
      schema_name: current.value.schema_name,
      table_name: current.value.table_name,
      column_name: current.value.column_name,
      page: codesPage.value,
      page_size: codesPageSize
    });
    if (seq !== codesLoadSeq) return;
    codes.value = res.data.items;
    codesTotal.value = res.data.total;
  } catch (e) {
    if (seq !== codesLoadSeq) return;
    lastError.value = `码值加载失败：${String(e)}`;
  } finally {
    if (seq === codesLoadSeq) codesLoading.value = false;
  }
}

function onCodesPage(p: number) {
  codesPage.value = p;
  loadCodes();
}
function onCodeSelection(rows: ValueDomainItem[]) {
  codeSelection.value = rows;
}

async function doConfirm(ids: number[], scope: string) {
  const { value: reason } = await ElMessageBox.prompt(
    `将确认 ${scope}（共 ${ids.length} 项，全批单事务；任一冲突整批 409 回滚）。理由：`,
    "批量确认值域",
    { confirmButtonText: "确认", cancelButtonText: "取消", inputPlaceholder: "必填理由" }
  ).catch(() => ({ value: "" }));
  if (!reason) return;
  try {
    const res = await batchConfirmValueDomains(ids, reason);
    ElMessage.success(
      `确认 ${res.data.confirmed.length} 项，幂等跳过已确认 ${res.data.no_change.length} 项`
    );
    await loadCodes();
    await load();
    syncCurrentGroup();
  } catch (e) {
    const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    if (detail && typeof detail === "object") {
      // 224 B1：兼容解析 conflicted/placeholder/deprecated 三类整批拒绝 id 并展示
      const d = detail as {
        message?: string;
        conflicted_ids?: number[];
        placeholder_ids?: number[];
        deprecated_ids?: number[];
      };
      let extra = "";
      if (d.conflicted_ids?.length) extra += `（冲突 id：${d.conflicted_ids.join("、")}）`;
      if (d.placeholder_ids?.length) extra += `（占位含义 id：${d.placeholder_ids.join("、")}）`;
      if (d.deprecated_ids?.length) extra += `（已废弃 id：${d.deprecated_ids.join("、")}）`;
      lastError.value = `${d.message || "整批拒绝"}${extra}`;
    } else {
      lastError.value = `批量确认失败：${String(detail || e)}`;
    }
  }
}

/** 224 B1：可审项 = 未确认且非冲突、非废弃、非占位含义；全过滤时明示原因 */
function confirmableIds(candidates: ValueDomainItem[]): number[] {
  return candidates
    .filter(
      (c) =>
        c.status !== "confirmed" &&
        c.status !== "deprecated" &&
        c.conflict_status !== "conflicted" &&
        !isPlaceholderMeaning(c.meaning)
    )
    .map(c => c.id);
}

function onBatchConfirm() {
  const ids = confirmableIds(codeSelection.value);
  if (!ids.length) {
    ElMessage.warning("所选条目为已确认、冲突、已废弃或仍为占位含义，请先补义/裁决");
    return;
  }
  doConfirm(ids, "所选码值");
}

function onGroupConfirm() {
  const ids = confirmableIds(codes.value);
  if (!ids.length || ids.length > 200) return;
  doConfirm(ids, "当前页整列可审项");
}

/**
 * PKG-FIX-1（P1-06 后半）：点击【裁决】打开多源证据对比对话框。
 * 列表项不含证据明细（166 F6 列白名单），先调详情接口加载全部 evidences；
 * 证据卡展示 来源类型/来源系统/观测含义/采样量/引用出处，支持一键采纳。
 */
async function onResolve(row: ValueDomainItem) {
  resolveRow.value = row;
  resolveMeaning.value = row.meaning || "";
  resolveReason.value = "";
  resolveError.value = "";
  resolveEvidences.value = [];
  resolveDialogOpen.value = true;
  resolveLoading.value = true;
  try {
    const res = await getValueDomainDetail(row.id);
    resolveEvidences.value = res.data.evidences ?? [];
  } catch (e) {
    resolveError.value = `证据加载失败：${String(e)}`;
  } finally {
    resolveLoading.value = false;
  }
}

function adoptMeaning(ev: ValueDomainEvidence) {
  resolveMeaning.value = ev.observed_meaning || "";
}

async function submitResolve() {
  if (!resolveRow.value) return;
  const meaning = resolveMeaning.value.trim();
  const reason = resolveReason.value.trim();
  if (!meaning || !reason) return;
  try {
    await resolveValueDomainConflict(resolveRow.value.id, { meaning, reason });
    ElMessage.success("已解除冲突（状态为 pending，确认无误后可勾选确认）");
    resolveDialogOpen.value = false;
    await loadCodes();
    await load();
    syncCurrentGroup();
  } catch (e) {
    const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    resolveError.value = `裁决失败：${String(detail || e)}`;
  }
}

// PKG-FIX-1：?conflicted=true 直达经 props 注入；setup 同步置位（父组件已同步解析
// query），onMounted 首次 load 即携带 conflicted_only，不产生二次全量请求；
// keep-alive 复用实例下后续 prop 变化再触发重载。
let mountedOnce = false;
watch(
  () => props.initialConflictedOnly,
  (v) => {
    if ((v === true || v === "true") && !conflictedOnly.value) {
      conflictedOnly.value = true;
      if (mountedOnce) load();
    }
  },
  { immediate: true }
);
onMounted(() => {
  mountedOnce = true;
  load();
});
</script>

<style scoped>
.vd-cluster .filter-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 8px;
}
.vd-cluster .f-item {
  width: 200px;
}
.vd-cluster .f-check {
  margin-right: 4px;
  white-space: nowrap;
}
.vd-cluster .pager {
  margin-top: 10px;
  justify-content: flex-end;
}
.vd-cluster :deep(.el-tag) {
  white-space: nowrap;
}
.vd-cluster .tag-gap {
  margin-left: 4px;
}
.vd-cluster .ev-item {
  margin-right: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.vd-cluster .action-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 0;
}
.vd-cluster .page-note {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 6px;
}
.vd-cluster .gap-v {
  margin-bottom: 8px;
}
/* PKG-FIX-1：证据对比卡片并排网格（窄屏自动折行） */
.vd-cluster .ev-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.vd-cluster .ev-card {
  padding: 10px;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  background: var(--el-fill-color-light);
}
.vd-cluster .ev-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
}
.vd-cluster .ev-src {
  flex: 1;
  overflow: hidden;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.vd-cluster .ev-meaning {
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 600;
  word-break: break-all;
}
.vd-cluster .ev-meta {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>

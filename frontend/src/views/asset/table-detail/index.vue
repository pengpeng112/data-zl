<template>
  <div v-loading="loading" class="asset-table-detail">
    <RePageHeader
      v-if="detail"
      :title="pageTitle"
      :subtitle="detail.business_desc_cn || detail.comment || '资产表详情、字段结构与直接关联关系。'"
    >
      <template #actions>
        <el-button v-perms="'ai.context.read'" type="primary" plain @click="aiDrawerOpen = true">AI 寻径 / 问口径</el-button>
        <el-button @click="goBack">返回表清单</el-button>
        <el-button v-perms="'asset.annotation'" type="primary" @click="openAnnotDialog">编辑注释</el-button>
      </template>
    </RePageHeader>

    <el-alert v-if="loadError" type="error" :closable="false" :title="loadError" show-icon>
      <template #default><el-button size="small" @click="loadAll">重试</el-button></template>
    </el-alert>
    <ReEmptyState v-else-if="notFound" title="表不存在" description="未找到该表（或来源不匹配），可能已下线或来源参数有误。" />

    <el-card v-if="detail" class="detail-card" shadow="never">
      <el-descriptions :column="3" border size="small">
        <el-descriptions-item label="Schema">{{
          detail.schema_name
        }}</el-descriptions-item>
        <el-descriptions-item label="表名">{{
          detail.table_name
        }}</el-descriptions-item>
        <el-descriptions-item label="中文表名">{{
          detail.table_name_cn || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="所属系统">{{
          detail.system_code || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="业务域">{{
          detail.domain || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="字段数">{{
          detail.column_count_actual ?? detail.column_count
        }}</el-descriptions-item>
        <el-descriptions-item label="业务描述" :span="2">{{
          detail.business_desc_cn || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="关联关系">{{
          detail.relation_count ?? 0
        }}</el-descriptions-item>
        <el-descriptions-item label="注释" :span="2">{{
          detail.comment || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="行数">{{
          detail.row_count_stats || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="字段数">{{
          detail.column_count_actual ?? detail.column_count
        }}</el-descriptions-item>
        <el-descriptions-item label="关联关系">{{
          detail.relation_count ?? 0
        }}</el-descriptions-item>
        <el-descriptions-item label="行数">{{
          detail.row_count_stats || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="置信度">{{
          detail.confidence || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="主键">{{
          detail.pk || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="来源">{{
          detail.source || "-"
        }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card class="detail-card section-card" shadow="never">
      <template #header>当前表关系图</template>
      <RelationGraph
        v-if="neighborGraph.nodes.length > 0 && !neighborLoading"
        :nodes="neighborGraph.nodes"
        :edges="neighborGraph.edges"
        height="420px"
        :center-table="`${schema}.${table}`"
        @node-click="goNode"
        @edge-click="showEdge"
      />
      <el-empty
        v-if="neighborGraph.nodes.length === 0 && !neighborLoading"
        description="暂无直接关联"
        :image-size="80"
      />
      <div v-if="neighborLoading" class="graph-loading">
        加载中...
      </div>
    </el-card>

    <el-card class="detail-card section-card" shadow="never">
      <template #header>
        字段列表 ({{ filteredColumns.length }})
        <span
          v-if="filteredColumns.length !== columns.length"
          class="muted-count"
        >
          / 共 {{ columns.length }}
        </span>
      </template>
      <div class="column-filter">
        <el-input
          v-model="colFilter.keyword"
          placeholder="搜索字段名/中文名/注释/业务说明"
          clearable
          class="column-keyword"
        />
        <el-select
          v-model="colFilter.nullable"
          placeholder="可空"
          clearable
          class="nullable-select"
        >
          <el-option label="是" value="Y" />
          <el-option label="否" value="N" />
        </el-select>
      </div>
      <el-table :data="filteredColumns" stripe max-height="400">
        <el-table-column prop="column_id" label="#" width="60" align="center" />
        <el-table-column
          prop="column_name"
          label="字段名"
          min-width="160"
          show-overflow-tooltip
        />
        <el-table-column
          prop="column_name_cn"
          label="中文名称"
          min-width="120"
          show-overflow-tooltip
        >
          <template #default="{ row }">
            {{ row.column_name_cn || "-" }}
          </template>
        </el-table-column>
        <el-table-column prop="data_type" label="类型" width="110" />
        <el-table-column prop="length" label="长度" width="70" align="center" />
        <el-table-column prop="nullable" label="可空" width="64" align="center">
          <template #default="{ row }">
            <el-tag
              :type="row.nullable === 'Y' ? 'success' : 'info'"
              size="small"
            >
              {{ row.nullable === "Y" ? "是" : "否" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="业务说明" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ row.business_desc_cn || row.comment || "-" }}</span>
            <el-tag
              v-if="row.value_desc_cn"
              size="small"
              type="warning"
              class="col-value-hint"
            >
              值域
            </el-tag>
            <el-tag
              v-if="row.is_sensitive"
              size="small"
              type="danger"
              class="col-value-hint"
            >
              敏感
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card class="detail-card section-card" shadow="never">
      <template #header>关联关系 ({{ relations.length }})</template>
      <el-table :data="relations" stripe>
        <el-table-column
          prop="from_table"
          label="来源表"
          min-width="180"
          show-overflow-tooltip
        />
        <el-table-column
          prop="to_table"
          label="目标表"
          min-width="180"
          show-overflow-tooltip
        />
        <el-table-column
          prop="join_condition"
          label="关联条件"
          min-width="280"
          show-overflow-tooltip
        />
        <el-table-column
          prop="cardinality"
          label="基数"
          width="100"
          align="center"
        />
        <el-table-column
          prop="confidence"
          label="置信度"
          width="80"
          align="center"
        />
        <el-table-column
          prop="validation_status"
          label="验证状态"
          width="100"
          align="center"
        >
          <template #default="{ row }">
            <el-tag
              :type="
                row.validation_status === 'verified'
                  ? 'success'
                  : row.validation_status === 'bounded'
                    ? 'warning'
                    : 'info'
              "
              size="small"
            >
              {{ row.validation_status || "-" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column
          prop="validation_metrics"
          label="指标"
          width="150"
          show-overflow-tooltip
        />
      </el-table>
    </el-card>

    <el-card class="detail-card section-card" shadow="never">
      <template #header>
        字段值域 ({{ valueDomainRows.length }})
        <span v-if="noDomainColumns.length" class="muted-count">
          / {{ noDomainColumns.length }} 个字段暂无值域
        </span>
      </template>
      <div v-if="valueDomainLoading" class="graph-loading">值域加载中...</div>
      <template v-else>
        <el-collapse v-if="groupedValueDomains.length > 0">
          <el-collapse-item
            v-for="group in groupedValueDomains"
            :key="group.column"
            :name="group.column"
          >
            <template #title>
              <span class="vd-column-name">{{ group.column }}</span>
              <el-tag size="small" type="info" class="vd-count">{{ group.rows.length }} 项</el-tag>
              <el-tag
                v-if="group.rows.some(r => r.domain_kind === 'trap')"
                size="small"
                type="danger"
                class="vd-count"
              >
                含陷阱
              </el-tag>
              <el-tag
                v-if="group.rows.some(r => r.conflict_status === 'conflicted')"
                size="small"
                type="warning"
                class="vd-count"
              >
                冲突
              </el-tag>
            </template>
            <el-table :data="group.rows" size="small" stripe>
              <el-table-column prop="code" label="值码" width="100" show-overflow-tooltip />
              <el-table-column prop="meaning" label="含义" min-width="180" show-overflow-tooltip />
              <el-table-column label="类型" width="80" align="center">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.domain_kind === 'trap' ? 'danger' : 'info'">
                    {{ vdKindLabel(row.domain_kind) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column
                prop="scope_condition"
                label="适用条件"
                min-width="120"
                show-overflow-tooltip
              />
              <el-table-column label="状态" width="86" align="center">
                <template #default="{ row }">
                  <el-tag
                    size="small"
                    :type="
                      row.status === 'confirmed'
                        ? 'success'
                        : row.status === 'pending'
                          ? 'warning'
                          : 'info'
                    "
                  >
                    {{ vdStatusLabel(row.status) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="version_no" label="版本" width="64" align="center" />
              <el-table-column label="来源" width="130" show-overflow-tooltip>
                <template #default="{ row }">
                  {{ row.evidence_count }} 条证据
                </template>
              </el-table-column>
            </el-table>
          </el-collapse-item>
        </el-collapse>
        <el-empty
          v-else
          description="暂无值域"
          :image-size="80"
        />
        <div v-if="noDomainColumns.length" class="no-domain-hint">
          以下字段暂无值域：{{ noDomainColumns.join("、") }}
        </div>
      </template>
    </el-card>

    <el-drawer v-model="edgeDrawerVisible" title="关系详情" size="500px">
      <el-descriptions
        v-if="selectedEdgeDetail"
        :column="1"
        border
        size="small"
      >
        <el-descriptions-item label="来源">{{
          selectedEdgeDetail.source
        }}</el-descriptions-item>
        <el-descriptions-item label="目标">{{
          selectedEdgeDetail.target
        }}</el-descriptions-item>
        <el-descriptions-item label="关联条件">{{
          selectedEdgeDetail.join_condition || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="基数">{{
          selectedEdgeDetail.cardinality || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="置信度">{{
          selectedEdgeDetail.confidence || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="验证等级">{{
          selectedEdgeDetail.validation_level || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="验证状态">
          <el-tag size="small">{{
            selectedEdgeDetail.validation_status || "-"
          }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="指标">{{
          selectedEdgeDetail.validation_metrics || "-"
        }}</el-descriptions-item>
        <el-descriptions-item label="备注">{{
          selectedEdgeDetail.note || "-"
        }}</el-descriptions-item>
      </el-descriptions>
    </el-drawer>

    <el-dialog v-model="annotDialogVisible" title="编辑注释" width="750px">
      <el-form label-width="100px" size="small">
        <el-form-item label="中文表名">
          <el-input v-model="annotForm.table_name_cn" />
        </el-form-item>
        <el-form-item label="业务描述">
          <el-input
            v-model="annotForm.business_desc_cn"
            type="textarea"
            :rows="2"
          />
        </el-form-item>
        <el-form-item label="表角色">
          <el-input v-model="annotForm.table_role" />
        </el-form-item>
      </el-form>
      <div class="dialog-action-row">
        <el-button v-perms="'asset.annotation'" type="primary" @click="saveTableAnnot">保存表注释</el-button>
      </div>
      <el-divider />
      <div
        v-for="col in columns"
        :key="col.column_id"
        class="column-annot-item"
      >
        <div class="column-annot-title">
          {{ col.column_name }}
        </div>
        <el-row :gutter="8">
          <el-col :span="8">
            <el-input
              v-model="columnAnnotForm[col.column_id].column_name_cn"
              placeholder="中文名"
              size="small"
            />
          </el-col>
          <el-col :span="8">
            <el-input
              v-model="columnAnnotForm[col.column_id].business_desc_cn"
              placeholder="业务描述"
              size="small"
            />
          </el-col>
          <el-col :span="8">
            <el-input
              v-model="columnAnnotForm[col.column_id].value_desc_cn"
              placeholder="值域描述"
              size="small"
            />
          </el-col>
        </el-row>
        <div class="column-annot-actions">
          <el-button
            size="small"
            type="primary"
            @click="saveColumnAnnot(col.column_id)"
          >
            保存
          </el-button>
        </div>
      </div>
    </el-dialog>

    <!-- F2（PKG-FIX-2）：表详情内嵌资产问答抽屉——以当前表为问答焦点，只读元数据寻径/问口径，永不执行 -->
    <el-drawer v-model="aiDrawerOpen" size="46%" :with-header="true" append-to-body
      :title="`资产问答 · ${schema}.${table}`">
      <ReAiCopilotInline
        :system-code="detail?.system_code || 'DATA_CENTER'"
        :context-table="`${schema}.${table}`"
        auto-brief-on-context />
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import RelationGraph from "@/views/asset/components/RelationGraph.vue";
import {
  getTableDetail,
  getTableColumns,
  getTableRelations,
  getGraphNeighbors,
  updateTableAnnotation,
  updateColumnAnnotation,
  listValueDomains,
  type TableDetail,
  type ColumnInfo,
  type RelationInfo,
  type GraphData,
  type GraphNode,
  type GraphEdge,
  type ValueDomainItem
} from "@/api/asset";
import { extractErrorDetail } from "@/utils/errorMessage";
import RePageHeader from "@/components/RePageHeader/index.vue";
import ReEmptyState from "@/components/ReEmptyState/index.vue";
import ReAiCopilotInline from "@/views/asset/ai-sql/components/ReAiCopilotInline.vue";

const route = useRoute();
const router = useRouter();
const schema = route.params.schema as string;
const table = route.params.table as string;
const loading = ref(true);
/** F2：表详情页 AI 问答抽屉（内嵌资产问答组件，问答焦点=当前表） */
const aiDrawerOpen = ref(false);

const loadError = ref("");
const notFound = ref(false);
const detail = ref<TableDetail | null>(null);
const columns = ref<ColumnInfo[]>([]);
const relations = ref<RelationInfo[]>([]);
const neighborGraph = ref<GraphData>({ nodes: [], edges: [] });
const neighborLoading = ref(true);

// 166 F1：值域区块（列粒度分组；B9 必带当前表 system_code 防同名表串源）
const valueDomainRows = ref<ValueDomainItem[]>([]);
const valueDomainLoading = ref(true);

const groupedValueDomains = computed(() => {
  const groups = new Map<string, ValueDomainItem[]>();
  for (const row of valueDomainRows.value) {
    const list = groups.get(row.column_name) || [];
    list.push(row);
    groups.set(row.column_name, list);
  }
  return Array.from(groups.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([column, rows]) => ({ column, rows }));
});

const noDomainColumns = computed(() => {
  const covered = new Set(valueDomainRows.value.map(r => r.column_name));
  return columns.value.map(c => c.column_name).filter(name => !covered.has(name));
});

function vdKindLabel(kind: string): string {
  return { enum: "枚举", threshold: "阈值", literal: "字面量", trap: "陷阱" }[kind] || kind;
}

function vdStatusLabel(status: string): string {
  return { pending: "待确认", confirmed: "已确认", deprecated: "已废弃" }[status] || status;
}

async function loadValueDomains() {
  valueDomainLoading.value = true;
  valueDomainRows.value = [];
  const systemCode = detail.value?.system_code;
  if (!systemCode) {
    // B9：无 system_code 不发请求（防串源），显示暂无值域
    valueDomainLoading.value = false;
    return;
  }
  try {
    // page_size=200 循环拉全，上限 5 页防失控（B9）
    const MAX_PAGES = 5;
    for (let pageNo = 1; pageNo <= MAX_PAGES; pageNo++) {
      const res = await listValueDomains({
        system_code: systemCode,
        schema_name: schema,
        table_name: table,
        page: pageNo,
        page_size: 200
      } as any);
      valueDomainRows.value.push(...res.data.items);
      if (res.data.items.length < 200) break;
    }
  } catch {
    valueDomainRows.value = [];
  } finally {
    valueDomainLoading.value = false;
  }
}
const edgeDrawerVisible = ref(false);
const selectedEdgeDetail = ref<GraphEdge | null>(null);

const colFilter = reactive({ keyword: "", nullable: "" });

const annotDialogVisible = ref(false);
const annotForm = reactive({
  table_name_cn: "",
  business_desc_cn: "",
  table_role: ""
});
const columnAnnotForm = ref<Record<number, { column_name_cn: string; business_desc_cn: string; value_desc_cn: string }>>({});

const filteredColumns = computed(() => {
  let list = columns.value;
  if (colFilter.keyword) {
    const kw = colFilter.keyword.toLowerCase();
    list = list.filter(
      c =>
        (c.column_name || "").toLowerCase().includes(kw) ||
        (c.column_name_cn || "").toLowerCase().includes(kw) ||
        (c.comment || "").toLowerCase().includes(kw) ||
        (c.business_desc_cn || "").toLowerCase().includes(kw)
    );
  }
  if (colFilter.nullable) {
    list = list.filter(c => c.nullable === colFilter.nullable);
  }
  return list;
});

/** PKG-POLISH-1：页头标题带中文表名（有治理成果才追加括号段） */
const pageTitle = computed(() => {
  const d = detail.value;
  if (!d) return "";
  return d.table_name_cn
    ? `${d.schema_name}.${d.table_name}（${d.table_name_cn}）`
    : `${d.schema_name}.${d.table_name}`;
});

const sourceCode = ref(String(route.query.source_code || ""));

async function loadAll() {
  loading.value = true;
  neighborLoading.value = true;
  loadError.value = "";
  notFound.value = false;
  try {
    const [dRes, cRes, rRes] = await Promise.all([
      getTableDetail(schema, table, sourceCode.value || undefined),
      getTableColumns(schema, table, sourceCode.value || undefined),
      getTableRelations(schema, table, sourceCode.value || undefined)
    ]);
    detail.value = dRes.data;
    columns.value = cRes.data;
    relations.value = rRes.data;
    loadValueDomains();
  } catch (error: any) {
    detail.value = null;
    columns.value = [];
    relations.value = [];
    if (error?.response?.status === 404) {
      notFound.value = true;
    } else {
      loadError.value = String(error?.response?.data?.detail || "表详情加载失败");
    }
  }

  try {
    // PKG-POLISH-1：优先带 system/source 四元组精确定位（多系统同名表不再 409），
    // detail 未就绪时回退旧 table 满串参数（唯一物理端点时兼容）。
    const d = detail.value;
    const nRes = await getGraphNeighbors(
      d?.system_code && d?.source_code
        ? {
            system_code: d.system_code,
            source_code: d.source_code,
            schema,
            table,
            depth: 1,
            direction: "both"
          }
        : {
            table: `${schema}.${table}`,
            depth: 1,
            direction: "both"
          }
    );
    neighborGraph.value = nRes.data;
  } catch {
    neighborGraph.value = { nodes: [], edges: [] };
  } finally {
    neighborLoading.value = false;
    loading.value = false;
  }
}

function goNode(node: GraphNode) {
  const parts = node.id.split(".");
  if (parts.length >= 2) {
    router.replace(`/asset/tables/${parts[0]}/${parts.slice(1).join(".")}`);
    loadAll();
  }
}

function showEdge(edge: GraphEdge) {
  selectedEdgeDetail.value = edge;
  edgeDrawerVisible.value = true;
}

function goBack() {
  // 返回保留表清单页筛选/分页（tables 页把自身 query 存在 back_query 中）
  const backQuery = route.query.back_query ? String(route.query.back_query) : "";
  router.push(backQuery ? `/asset/tables?${backQuery}` : "/asset/tables");
}

function openAnnotDialog() {
  annotForm.table_name_cn = (detail.value as any)?.table_name_cn || "";
  annotForm.business_desc_cn = (detail.value as any)?.business_desc_cn || "";
  annotForm.table_role = (detail.value as any)?.table_role || "";

  const map: Record<number, { column_name_cn: string; business_desc_cn: string; value_desc_cn: string }> = {};
  for (const col of columns.value) {
    map[col.column_id] = {
      column_name_cn: (col as any).column_name_cn || "",
      business_desc_cn: (col as any).business_desc_cn || "",
      value_desc_cn: (col as any).value_desc_cn || ""
    };
  }
  columnAnnotForm.value = map;
  annotDialogVisible.value = true;
}

function saveTableAnnot() {
  updateTableAnnotation((detail.value as any)?.id, { ...annotForm })
    .then(() => {
      ElMessage.success("表注释已保存");
      annotDialogVisible.value = false;
      loadAll();
    })
    .catch(error => {
      ElMessage.error(extractErrorDetail(error, "表注释保存失败"));
    });
}

function saveColumnAnnot(colId: number) {
  const form = columnAnnotForm.value[colId];
  if (!form) return;
  updateColumnAnnotation(colId, { ...form })
    .then(() => {
      ElMessage.success("字段注释已保存");
    })
    .catch(error => {
      ElMessage.error(extractErrorDetail(error, "字段注释保存失败"));
    });
}

onMounted(loadAll);
</script>


<style scoped>
.asset-table-detail {
  min-height: calc(100vh - 84px);
  padding: 20px;
  background: var(--re-page-bg);
}

.detail-card {
  border: 1px solid var(--re-border-color);
  border-radius: var(--re-radius-md);
  box-shadow: var(--re-shadow-sm);
}

.section-card {
  margin-top: 12px;
}

.muted-count {
  color: var(--re-text-secondary);
  font-size: 12px;
}

.column-filter {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}

.column-keyword { width: 240px; }
.nullable-select { width: 90px; }

.graph-loading {
  padding: 40px;
  color: var(--re-text-secondary);
  text-align: center;
}

.vd-column-name {
  margin-right: 8px;
  font-weight: 600;
}

.vd-count {
  margin-left: 6px;
}

.col-value-hint {
  margin-left: 4px;
}

.no-domain-hint {
  margin-top: 8px;
  color: var(--re-text-secondary);
  font-size: 12px;
}

.dialog-action-row,
.column-annot-actions {
  text-align: right;
}

.dialog-action-row {
  margin-bottom: 12px;
}

.column-annot-item {
  margin-bottom: 10px;
  padding: 8px;
  border: 1px solid var(--re-border-color);
  border-radius: var(--re-radius-sm);
  background: var(--re-card-bg);
}

.column-annot-title {
  margin-bottom: 6px;
  color: var(--re-text-primary);
  font-weight: 600;
}

.column-annot-actions {
  margin-top: 6px;
}
</style>

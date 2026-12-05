<template>
  <div class="asset-graph-page">
    <RePageHeader
      title="关系图谱"
      subtitle="知识图谱：业务系统 → Schema/库 → 表 → 字段。单击节点下钻，拖拽查看关系。"
    >
      <template #actions>
        <el-button v-perms="'ai.context.read'" type="primary" plain @click="goAiCopilot">AI 问口径</el-button>
      </template>
    </RePageHeader>

    <!-- 工具栏 + 图表：169 G2 错误态保留工具栏（用户可切 explore 等轻量模式自救），仅 loading 隐藏 -->
    <template v-if="state !== 'loading'">
      <div v-if="filters.view_mode === 'overview'" class="graph-breadcrumb" aria-label="图谱下钻路径">
        <el-button text :disabled="overviewLevel === 'system'" @click="goOverviewLevel('system')">业务系统</el-button>
        <template v-if="['schema', 'object', 'field'].includes(overviewLevel)">
          <span>›</span>
          <el-button text :disabled="overviewLevel === 'schema'" @click="goOverviewLevel('schema')">
            {{ filters.system_code ? (systemNameMap[filters.system_code] || filters.system_code) : "Schema / 库" }}
          </el-button>
        </template>
        <template v-if="['object', 'field'].includes(overviewLevel)">
          <span>›</span>
          <el-button text :disabled="overviewLevel === 'object'" @click="goOverviewLevel('object')">
            {{ filters.schema || "表" }}
          </el-button>
        </template>
        <span v-if="overviewLevel === 'field'">› 字段</span>
        <span class="graph-breadcrumb-hint">单击节点进入下一层 · 拖拽/滚轮缩放</span>
      </div>
      <GraphToolbar
        :filters="filters"
        :locate="locate"
        :options="options"
        :normalized="normalized"
        :current-view-mode="currentViewMode"
        :view-mode-options="viewModeOptions"
        :graph-engine="graphEngine"
        :loading="loading"
        :selected-node-id="selectedNodeId"
        :meta="graphMeta"
        @update:filters="onUpdateFilters"
        @update:locate="onUpdateLocate"
        @view-mode-change="changeViewMode"
        @engine-change="changeEngine"
        @load-chain="loadChain"
        @global-search="globalSearch"
        @back-global="backToGlobal"
        @load-data="loadData"
        @refresh="refreshGraphOnly"
        @sample-pass="showSamplePass"
        @reset="resetFilters"
      />

      <el-card v-if="filters.view_mode === 'path'" shadow="never" class="path-panel">
        <div class="path-form">
          <el-select
            v-model="pathForm.from"
            filterable
            remote
            clearable
            placeholder="起点表（如 HIS.PAT_VISIT）"
            :remote-method="searchPathOptions"
            :loading="pathSearching"
            class="path-select"
          >
            <el-option
              v-for="item in pathOptions"
              :key="item.physical_key"
              :label="`${item.technical_name || item.physical_key}${item.display_name && item.display_name !== item.technical_name ? '（' + item.display_name + '）' : ''}`"
              :value="item.physical_key"
            />
          </el-select>
          <span class="path-arrow">→</span>
          <el-select
            v-model="pathForm.to"
            filterable
            remote
            clearable
            placeholder="终点表"
            :remote-method="searchPathOptions"
            :loading="pathSearching"
            class="path-select"
          >
            <el-option
              v-for="item in pathOptions"
              :key="item.physical_key"
              :label="`${item.technical_name || item.physical_key}${item.display_name && item.display_name !== item.technical_name ? '（' + item.display_name + '）' : ''}`"
              :value="item.physical_key"
            />
          </el-select>
          <el-select v-model="pathForm.direction" class="path-direction" placeholder="方向">
            <el-option label="双向" value="both" />
            <el-option label="正向" value="out" />
            <el-option label="反向" value="in" />
          </el-select>
          <el-input-number v-model="pathForm.max_hops" :min="1" :max="8" controls-position="right" />
          <el-button type="primary" :loading="pathLoading" :disabled="!pathForm.from || !pathForm.to" @click="doPathQuery">查询路径</el-button>
        </div>
        <el-alert v-if="pathError" type="error" :closable="false" :title="pathError" show-icon class="path-status">
          <template #default><el-button size="small" @click="doPathQuery">重试</el-button></template>
        </el-alert>
        <el-table v-if="pathResult?.path?.length" :data="pathResult.hops" size="small" class="path-status" border>
          <el-table-column label="#" type="index" width="50" align="center" />
          <el-table-column prop="from" label="从" min-width="160" show-overflow-tooltip />
          <el-table-column prop="to" label="到" min-width="160" show-overflow-tooltip />
          <el-table-column prop="join_condition" label="关联条件" min-width="200" show-overflow-tooltip />
          <el-table-column prop="confidence" label="置信度" width="80" align="center" />
          <el-table-column prop="validation_status" label="验证状态" width="110" align="center" />
        </el-table>
        <ReEmptyState
          v-else-if="pathState === 'none'"
          title="未找到关联路径"
          :description="`在方向与 ${pathForm.max_hops} 跳上限内，未发现这两张表之间的可达路径。`"
          class="path-status"
        />
      </el-card>

      <el-card v-if="locate.search_results.length" shadow="never" class="path-panel">
        <template #header>同名资产候选（{{ locate.search_results.length }}）— 点击选择中心表</template>
        <el-table :data="locate.search_results" size="small" max-height="220" @row-click="pickLocateCandidate">
          <el-table-column prop="physical_key" label="物理键" min-width="220" show-overflow-tooltip />
          <el-table-column prop="display_name" label="中文名" min-width="140" show-overflow-tooltip />
          <el-table-column prop="system_code" label="系统" width="110" align="center" />
          <el-table-column prop="schema_name" label="Schema" width="110" />
        </el-table>
      </el-card>

      <el-alert
        v-if="graphLoadNotice"
        class="graph-load-alert"
        type="warning"
        show-icon
        :closable="false"
        :title="graphLoadNotice"
      />
      <el-alert v-if="diagnosticWarnings.length" class="graph-load-alert" type="warning" show-icon :closable="false" :title="diagnosticWarnings.join('；')" />
      <GraphLegendFilters
        v-model:relation-types="legendRelationTypes"
        v-model:confidences="legendConfidences"
        v-model:show-review-layer="filters.show_review_layer"
        class="graph-legend-filter"
      />
      <div class="graph-workspace">
      <div v-loading="loading" :element-loading-text="graphLoadingText" class="graph-wrap">
        <template v-if="graphData.nodes.length && (graphData.edges.length || filters.view_mode === 'overview')">
          <component
            :is="graphEngine === 'g6' ? AdvancedRelationGraph : RelationGraph"
            ref="graphRef"
            :key="renderKey"
            :nodes="visibleGraphData.nodes"
            :edges="visibleGraphData.edges"
            :focus-keyword="filters.keyword"
            :group-by="filters.group_by"
            :center-table="centerTable"
            :selected-node-id="selectedNodeId"
            :show-review-layer="filters.show_review_layer && Boolean(currentViewMode?.show_review_layer)"
            :layout-mode="filters.layout_mode"
            :aggregate-groups="filters.aggregate_groups"
            :aggregation-threshold="8"
            :view-mode="filters.view_mode"
            :system-names="systemNameMap"
            :source-names="sourceNameMap"
            height="calc(100vh - 280px)"
            @node-click="selectNode"
            @node-activate="toggleNodeExpansion"
            @edge-click="showEdge"
            @render-error="handleRenderError"
          />
          <div class="engine-status">
            <el-tag size="small" :type="graphEngine === 'g6' ? 'success' : 'info'" disable-transitions>
              当前引擎：{{ graphEngine === "g6" ? "G6 高级图" : "内置 SVG" }}
            </el-tag>
            <span v-if="graphEngine === 'svg' && graphLoadNotice" class="engine-reason">降级原因：{{ graphLoadNotice }}</span>
          </div>
        </template>
        <ReEmptyState
          v-else-if="hasAnyData"
          title="暂无可展示关系"
          description="请调整系统、Schema、关系等级或中心表条件后重新加载。"
        />
        <ReEmptyState
          v-else
          title="筛选结果为空"
          description="当前条件未命中任何关系，可清空条件或调整筛选后重试。"
        >
          <template #action>
            <el-button type="primary" @click="resetFilters">清空条件</el-button>
          </template>
        </ReEmptyState>
      </div>
      <GraphInspector
        :open="inspectorOpen"
        :node="selectedNode"
        :edge="selectedEdge"
        @close="inspectorOpen = false"
        @open-table="openTable"
      />
      </div>
    </template>

    <!-- 错误面板：auth/permission/api/contract 统一展示，可重试（169 G2：独立 v-if，与工具栏并存；
         171 T3：仅在错误态显示——成功/空态后旧 errorInfo 不得继续盖版） -->
    <div v-if="errorInfo && isErrorState" class="graph-error-panel">
      <el-result
        :icon="errorIcon"
        :title="errorInfo.title"
        :sub-title="errorDescription"
      >
        <template #extra>
          <el-button v-if="errorInfo.canRetry" type="primary" @click="retryPage">重试</el-button>
          <el-button @click="resetFilters">重置条件</el-button>
        </template>
      </el-result>
      <p class="graph-error-correlation">关联编号：{{ errorInfo.correlationId }}</p>
    </div>

    <!-- 初始 loading -->
    <div v-else-if="state === 'loading'" class="graph-loading-page">
      <el-skeleton :rows="6" animated />
    </div>

  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import ReEmptyState from "@/components/ReEmptyState/index.vue";
import RePageHeader from "@/components/RePageHeader/index.vue";
import AdvancedRelationGraph from "@/views/asset/components/AdvancedRelationGraph.vue";
import GraphInspector from "@/views/asset/components/GraphInspector.vue";
import GraphLegendFilters from "@/views/asset/components/GraphLegendFilters.vue";
import GraphToolbar, { type GraphEngine } from "@/views/asset/components/GraphToolbar.vue";
import RelationGraph from "@/views/asset/components/RelationGraph.vue";
import { normalizeGraphData } from "@/views/asset/graph/graphNormalize";
import { decideGraphLoadPolicy, shouldDowngradeOverview } from "@/views/asset/graph/graphLoadPolicy";
import {
  classifyGraphError,
  contractErrorInfo,
  validateGraphData,
  type GraphErrorInfo,
  type GraphPageState
} from "@/views/asset/graph/graphErrors";
import { getGraph, getGraphDiagnostics, getGraphFilterOptions, getGraphNeighbors, getGraphOptions, getGraphOverview, getRelationPath, listSources, searchGraphTables, type GraphData, type GraphEdge, type GraphMeta, type GraphNode, type GraphOptionsData, type GraphViewMode, type GraphTableSearchItem, type RelationPathResult } from "@/api/asset";
import { extractErrorDetail } from "@/utils/errorMessage";
import { collapseExpansion, createExploreState, mergeExpansion } from "@/views/asset/graph/graphExploreState";

type LayoutMode = "force" | "layered" | "grouped" | "radial" | "hierarchy";

const route = useRoute();
const router = useRouter();
const loading = ref(false);
const inspectorOpen = ref(false);
const graphRef = ref<{ focusNode?: (id: string) => Promise<void> } | null>(null);
const selectedEdge = ref<GraphEdge | null>(null);
const selectedNode = ref<GraphNode | null>(null);
const selectedNodeId = ref("");
const centerTable = ref("");
const overviewLevel = ref<"system" | "source" | "schema" | "object" | "field">("system");
// 169 G2：overview 失败自动降级 system 层的一次性防重入标志
let overviewDowngraded = false;
const fieldParentKey = ref("");
const graphEngine = ref<GraphEngine>("g6");
const graphLoadNotice = ref("");
const diagnosticWarnings = ref<string[]>([]);
const graphData = ref<GraphData>({ nodes: [], edges: [] });
let exploreState = createExploreState(graphData.value);
const expansionPending = new Set<string>();
const legendRelationTypes = ref(["formal", "candidate", "dependency"]);
const legendConfidences = ref(["A", "B", "C", "D"]);
const graphMeta = ref<GraphMeta | null>(null);
const renderKey = ref(0);
const options = reactive<GraphOptionsData>({ systems: [], sources: [], schemas: [], domains: [], validation_statuses: [], confidences: [], relation_types: [], view_modes: [] });
const allSourceOptions = ref<NonNullable<GraphOptionsData["source_options"]>>([]);
const systemNameMap = computed(() => Object.fromEntries((options.system_options || []).map(item => [item.value, item.label])));
const sourceNameMap = computed(() => Object.fromEntries(
  [...allSourceOptions.value, ...(options.source_options || [])].map(item => [item.value, item.label])
));

// 108号 §五：明确状态机
const state = ref<GraphPageState>("initial");
const errorInfo = ref<GraphErrorInfo | null>(null);
const optionsReady = ref(false);

const filters = reactive({
  view_mode: "table",
  group_by: "schema" as "system" | "source" | "schema" | "domain",
  system_code: "",
  source_code: "",
  schema: "",
  domain: "",
  validation_status: "",
  confidence: "A",
  keyword: "",
  limit: 120,
  include_candidates: false,
  include_dependencies: false,
  show_review_layer: false,
  layout_mode: "force" as LayoutMode,
  aggregate_groups: false
});

/** F2（PKG-FIX-2）：跨页唤起——带当前系统筛选跳资产问答助手（只读元数据问答，永不执行） */
function goAiCopilot() {
  router.push({ path: "/asset/ai-sql", query: { mode: "copilot", system: filters.system_code || "DATA_CENTER" } });
}

const locate = reactive({
  table: "",
  physical_key: "",
  search_results: [] as GraphTableSearchItem[],
  depth: 2 as 1 | 2 | 3,
  direction: "both" as "in" | "out" | "both"
});

const viewModeOptions = computed(() => options.view_modes.filter(item => !item.deprecated && ["overview", "path", "explore", "review"].includes(item.code)).map(item => ({ label: item.label, value: item.code })));
const currentViewMode = computed<GraphViewMode | undefined>(() => options.view_modes.find(item => item.code === filters.view_mode));
const graphLoadingText = computed(() => filters.view_mode === "overview" ? "正在加载资产概览" : filters.view_mode === "explore" ? "正在加载关系探索" : filters.view_mode === "path" ? "正在查询关联路径" : "正在加载证据视图");
const isErrorState = computed(() => ["auth_error", "permission_error", "api_error", "contract_error"].includes(state.value));
const errorIcon = computed(() => {
  if (state.value === "auth_error") return "error";
  if (state.value === "permission_error") return "warning";
  return "error";
});
const errorDescription = computed(() => errorInfo.value?.description || "");
const hasAnyData = computed(() => graphData.value.nodes.length > 0 || graphData.value.edges.length > 0);
const visibleGraphData = computed<GraphData>(() => ({
  ...graphData.value,
  edges: graphData.value.edges.filter(edge => {
    const relationType = edge.relation_type || "formal";
    const confidence = edge.confidence || "A";
    return legendRelationTypes.value.includes(relationType) && legendConfidences.value.includes(confidence);
  })
}));
const selectedNodeDisplayKey = computed(() => selectedNode.value?.display_id || selectedNode.value?.id || "");
const selectedEdgeDetailKey = computed(() => {
  const layer = selectedEdge.value?.relation_layer;
  return ["hierarchy", "aggregated"].includes(layer || "") ? "" : selectedEdge.value?.id || "";
});

const normalized = computed(() => normalizeGraphData(graphData.value.nodes, graphData.value.edges, {
  groupBy: filters.group_by,
  focusKeyword: filters.keyword,
  centerTable: centerTable.value,
  selectedNodeId: selectedNodeId.value,
  showReviewLayer: filters.show_review_layer && Boolean(currentViewMode.value?.show_review_layer),
  systemNames: systemNameMap.value,
  sourceNames: sourceNameMap.value
  }));

function applyModeDefaults(mode: GraphViewMode) {
  filters.group_by = mode.group_by;
  filters.confidence = mode.confidence || "";
  filters.validation_status = mode.validation_status || "";
  filters.include_candidates = mode.include_candidates;
  filters.include_dependencies = mode.include_dependencies;
  filters.show_review_layer = Boolean(mode.show_review_layer);
  filters.layout_mode = mode.layout_mode;
  if (mode.code === "overview") {
    filters.group_by = "system";
    filters.confidence = "";
    filters.validation_status = "";
    // 概览默认 Neo4j 式力导向：系统分散，有关系则连线
    filters.layout_mode = "force";
  }
}

// 146 E1：路径查询子模式（调用既有 /relations/path，双端远程选择 + 方向/跳数 + 三态）
const pathForm = reactive({
  from: "",
  to: "",
  direction: "both" as "both" | "out" | "in",
  max_hops: 4
});
const pathOptions = ref<GraphTableSearchItem[]>([]);
const pathSearching = ref(false);
const pathLoading = ref(false);
const pathState = ref<"idle" | "found" | "none" | "error">("idle");
const pathError = ref("");
const pathResult = ref<RelationPathResult | null>(null);

async function searchPathOptions(query: string) {
  const keyword = query.trim();
  if (!keyword) {
    pathOptions.value = [];
    return;
  }
  pathSearching.value = true;
  try {
    const res = await searchGraphTables({ q: keyword, limit: 20 });
    pathOptions.value = res.data.items || [];
  } catch {
    pathOptions.value = [];
  } finally {
    pathSearching.value = false;
  }
}

function pathGraphData(result: RelationPathResult): GraphData {
  if (!result.path || result.path.length < 2) return { nodes: [], edges: [] };
  const seen = new Set<string>();
  const nodes: GraphNode[] = [];
  for (const tableName of result.path) {
    if (seen.has(tableName)) continue;
    seen.add(tableName);
    const parts = tableName.split(".");
    nodes.push({
      id: tableName,
      label: parts.length > 1 ? parts[1] : tableName,
      schema_name: parts.length > 1 ? parts[0] : "?",
      table_name: parts.length > 1 ? parts[1] : tableName,
      category: parts.length > 1 ? parts[0] : "?"
    });
  }
  const edges: GraphEdge[] = result.hops.map((hop, index) => ({
    id: `${hop.from}->${hop.to}#${index}`,
    source: hop.from,
    target: hop.to,
    label: hop.join_condition,
    join_condition: hop.join_condition,
    validation_status: hop.validation_status,
    validation_metrics: hop.validation_metrics
  }));
  return { nodes, edges };
}

async function doPathQuery() {
  if (!pathForm.from || !pathForm.to) return;
  pathLoading.value = true;
  pathError.value = "";
  try {
    const res = await getRelationPath(pathForm.from, pathForm.to, {
      direction: pathForm.direction,
      max_hops: pathForm.max_hops
    });
    pathResult.value = res.data;
    if (res.data?.path?.length) {
      graphData.value = pathGraphData(res.data);
      graphMeta.value = null;
      selectedNodeId.value = "";
      centerTable.value = pathForm.from;
      state.value = "success";
      pathState.value = "found";
    } else {
      graphData.value = { nodes: [], edges: [] };
      state.value = "empty";
      pathState.value = "none";
    }
  } catch (error) {
    pathResult.value = null;
    graphData.value = { nodes: [], edges: [] };
    state.value = "empty";
    pathState.value = "error";
    pathError.value = extractErrorDetail(error, "关联路径查询失败");
  } finally {
    pathLoading.value = false;
  }
}

function pickLocateCandidate(row: GraphTableSearchItem) {
  locate.physical_key = row.physical_key;
  locate.table = row.table_name || row.physical_key;
  locate.search_results = [];
  void loadChain();
}

function changeViewMode(value: string) {
  filters.view_mode = value;
  applyViewMode();
}

// 178 R2（C6）：工具栏单向数据流——子组件不再直接改 props，
// 统一 emit update:filters / update:locate，父组件对已有 reactive 对象
// 做 Object.assign 合并（保留引用，不整体替换）。
function onUpdateFilters(next: typeof filters) {
  Object.assign(filters, next);
}

function onUpdateLocate(next: typeof locate) {
  Object.assign(locate, next);
}

function changeEngine(value: GraphEngine) {
  graphEngine.value = value;
  refreshGraphOnly();
}

function applyViewMode() {
  selectedNodeId.value = "";
  const mode = currentViewMode.value;
  if (!mode) return;
  applyModeDefaults(mode);
  if (mode.code === "explore" || mode.requires_table) {
    if (locate.physical_key || locate.table.trim()) {
      loadChain();
    } else {
      refreshGraphOnly();
      ElMessage.warning("请输入中心表后查看上下游链路");
    }
    return;
  }
  loadData();
}

function refreshGraphOnly() {
  renderKey.value += 1;
}

function applyGraphLoadPolicy(data: GraphData) {
  const policy = decideGraphLoadPolicy({
    nodeCount: data.nodes.length,
    edgeCount: data.edges.length,
    viewMode: filters.view_mode,
    graphEngine: graphEngine.value,
    aggregateGroups: filters.aggregate_groups
  });
  graphLoadNotice.value = policy.notice;
  if (policy.shouldAggregate) filters.aggregate_groups = true;
  if (policy.shouldUseSvg) graphEngine.value = "svg";
  if (policy.shouldAggregate || policy.shouldUseSvg) ElMessage.warning(policy.notice);
}

function routeQueryText(value: unknown) {
  return Array.isArray(value) ? String(value[0] || "") : String(value || "");
}

function applyRouteQueryFilters() {
  const keyword = routeQueryText(route.query.keyword).trim();
  const validationStatus = routeQueryText(route.query.validation_status).trim();
  const confidence = routeQueryText(route.query.confidence).trim();
  const groupBy = routeQueryText(route.query.group_by).trim();
  const showReviewLayer = routeQueryText(route.query.show_review_layer).trim().toLowerCase();
  if (keyword) filters.keyword = keyword;
  if (validationStatus && options.validation_statuses.includes(validationStatus)) {
    filters.validation_status = validationStatus;
  }
  if (confidence) filters.confidence = confidence;
  if (["system", "source", "schema", "domain"].includes(groupBy)) filters.group_by = groupBy as typeof filters.group_by;
  if (["1", "true", "yes"].includes(showReviewLayer) && currentViewMode.value?.show_review_layer) filters.show_review_layer = true;
}

function routeViewMode() {
  // /asset/relations 兼容 redirect 使用 view_mode=path；外部链接也可能带 mode=path。
  const code = (routeQueryText(route.query.view_mode) || routeQueryText(route.query.mode)).trim();
  const selected = options.view_modes.find(item => item.code === code);
  return selected?.deprecated ? options.view_modes.find(item => item.code === "overview") : selected;
}

// 108号 P0-01：筛选默认值只来自后端 options.view_modes，前端不猜测状态
async function loadOptions() {
  optionsReady.value = false;
  try {
    const res = await getGraphOptions();
    Object.assign(options, res.data);
    allSourceOptions.value = [...(options.source_options || options.sources.map(value => ({ value, label: value })) )];
    optionsReady.value = true;
    const mode = routeViewMode() || options.view_modes.find(item => item.code === "overview") || currentViewMode.value || options.view_modes.find(item => item.code === "table") || options.view_modes[0];
    if (mode) {
      filters.view_mode = mode.code;
      applyModeDefaults(mode);
      applyRouteQueryFilters();
    }
    return true;
  } catch (err) {
    const info = classifyGraphError(err);
    state.value = info.state === "api_error" ? "api_error" : info.state;
    errorInfo.value = {
      ...info,
      title: "图谱配置加载失败",
      description: "无法获取图谱筛选选项，请确认后端服务正常。",
    };
    return false;
  }
}

// E7：请求序号守卫——并发触发时仅最后一次请求的结果生效（防旧响应覆盖新状态）。
let loadDataSeq = 0;
let sourceOptionsSeq = 0;
let chainSeq = 0;

async function handleSystemChange() {
  // system_code and source_code are distinct dimensions.  A system change
  // resets the child connection and narrows it to the selected system.
  filters.source_code = "";
  const seq = ++sourceOptionsSeq;
  try {
    const res = await listSources(filters.system_code ? { system_code: filters.system_code } : undefined);
    if (seq !== sourceOptionsSeq) return;
    options.source_options = (res.data || []).map(source => ({
      value: source.source_code,
      label: source.source_name_cn || source.source_code
    }));
  } catch {
    if (seq !== sourceOptionsSeq) return;
    options.source_options = [...allSourceOptions.value];
  }
  await loadData();
}

async function loadDiagnostics() {
  try {
    const res = await getGraphDiagnostics();
    diagnosticWarnings.value = res.data?.warnings || [];
  } catch {
    // diagnostics 失败与主图隔离，不阻断页面（108号 §五.4）
    diagnosticWarnings.value = ["图谱诊断接口暂时不可用，不影响图谱展示"];
  }
}

async function loadCascadeOptions() {
  if (filters.view_mode !== "overview" || overviewLevel.value === "field") return;
  try {
    const res = await getGraphFilterOptions({
      system_code: filters.system_code || undefined,
      source_code: filters.source_code || undefined,
      schema: filters.schema || undefined,
      next_level: overviewLevel.value
    });
    if (overviewLevel.value === "system") options.system_options = res.data.items;
    if (overviewLevel.value === "source") options.source_options = res.data.items;
    if (overviewLevel.value === "schema") options.schema_options = res.data.items;
    if (overviewLevel.value === "object") options.domain_options = res.data.business_domains;
  } catch {
    // 主概览请求仍会返回可见错误，级联选项失败不覆盖主状态。
  }
}

function emptyState() {
  const hasFilters = Boolean(
    filters.system_code || filters.source_code || filters.schema || filters.domain
    || filters.validation_status || filters.keyword || filters.confidence
  );
  state.value = hasFilters ? "filter_empty" : "empty";
}

async function loadData() {
  if (filters.view_mode === "path") {
    // 路径模式不加载全量图，等待用户在路径面板发起查询。
    if (pathState.value !== "found") {
      state.value = "empty";
    }
    return;
  }
  const seq = ++loadDataSeq;
  loading.value = true;
  state.value = "loading";
  centerTable.value = "";
  selectedNodeId.value = "";
  try {
    if (filters.view_mode === "overview") {
      await loadCascadeOptions();
      // 169 G2：当前层级失败自动降级到业务系统层重试一次（后端已修复 N+1，
      // 此为韧性层：层级参数/过滤异常时不再直接进错误面板死循环）
      const fetchOverview = () =>
        getGraphOverview({
          level: overviewLevel.value,
          parent_physical_key: overviewLevel.value === "field" ? fieldParentKey.value : undefined,
          system_code: filters.system_code || undefined,
          source_code: filters.source_code || undefined,
          schema: filters.schema || undefined,
          domain: filters.domain || undefined,
          limit: overviewLevel.value === "system" ? 40 : 120
        });
      let overview;
      try {
        overview = await fetchOverview();
      } catch (overviewError) {
        if (seq !== loadDataSeq) return;
        if (shouldDowngradeOverview(overviewLevel.value, overviewDowngraded)) {
          overviewDowngraded = true;
          overviewLevel.value = "system";
          filters.system_code = "";
          filters.source_code = "";
          filters.schema = "";
          filters.domain = "";
          ElMessage.warning("当前层级加载失败，已自动降级到业务系统层重试");
          overview = await fetchOverview();
        } else {
          throw overviewError;
        }
      }
      if (seq !== loadDataSeq) return;
      const data = overview.data.data;
      graphData.value = data;
      graphMeta.value = data.meta || null;
      if (overviewLevel.value === "field") {
        centerTable.value = fieldParentKey.value;
        selectedNodeId.value = fieldParentKey.value;
        filters.layout_mode = "radial";
      }
      state.value = data.nodes.length ? "success" : "empty";
      return;
    }
    const res = await getGraph({
      system_code: filters.system_code || undefined,
      source_code: filters.source_code || undefined,
      schema: filters.schema || undefined,
      domain: filters.domain || undefined,
      validation_status: filters.validation_status || undefined,
      confidence: filters.confidence || undefined,
      keyword: filters.keyword || undefined,
      limit: filters.limit,
      include_candidates: filters.include_candidates,
      include_dependencies: filters.include_dependencies
    });
    if (seq !== loadDataSeq) return;
    const data = res.data;
    if (!validateGraphData(data)) {
      state.value = "contract_error";
      errorInfo.value = contractErrorInfo(new Error("graph data structure invalid"));
      return;
    }
    graphData.value = data;
    graphMeta.value = data.meta || null;
    applyGraphLoadPolicy(data);
    if (data.nodes.length && data.edges.length) {
      state.value = "success";
    } else {
      emptyState();
    }
  } catch (err) {
    if (seq !== loadDataSeq) return;
    graphData.value = { nodes: [], edges: [] };
    graphMeta.value = null;
    const info = classifyGraphError(err);
    state.value = info.state;
    errorInfo.value = info;
  } finally {
    if (seq === loadDataSeq) {
      loading.value = false;
    }
  }
}

async function loadChain() {
  const exploreMode = options.view_modes.find(item => item.code === "explore");
  if (exploreMode) {
    filters.view_mode = exploreMode.code;
    applyModeDefaults(exploreMode);
  }
  const seq = ++chainSeq;
  let physicalKey = locate.physical_key.trim();
  if (!physicalKey && locate.table.trim()) {
    try {
      const search = await searchGraphTables({
        q: locate.table.trim(),
        system_code: filters.system_code || undefined,
        source_code: filters.source_code || undefined,
        schema: filters.schema || undefined,
        limit: 30
      });
      if (seq !== chainSeq) return;
      locate.search_results = search.data.items;
      if (search.data.items.length !== 1) {
        ElMessage.warning(search.data.items.length ? "找到多个同名资产，请补充业务系统、数据连接或 Owner 后再展开" : "未找到唯一中心资产");
        return;
      }
      physicalKey = search.data.items[0].physical_key;
      locate.physical_key = physicalKey;
    } catch (err) {
      if (seq !== chainSeq) return;
      const info = classifyGraphError(err);
      state.value = info.state;
      errorInfo.value = info;
      return;
    }
  }
  if (!physicalKey) {
    ElMessage.warning("请输入要定位的表名");
    return;
  }
  loading.value = true;
  state.value = "loading";
  try {
    const res = await getGraphNeighbors({
      center_physical_key: physicalKey,
      depth: locate.depth,
      direction: locate.direction,
      limit: filters.limit
    });
    if (seq !== chainSeq) return;
    if (!validateGraphData(res.data)) {
      state.value = "contract_error";
      errorInfo.value = contractErrorInfo(new Error("neighbors data structure invalid"));
      return;
    }
    graphData.value = res.data;
    exploreState = createExploreState(res.data);
    graphMeta.value = res.data.meta || null;
    applyGraphLoadPolicy(res.data);
    centerTable.value = physicalKey;
    selectedNodeId.value = res.data.nodes[0]?.id || physicalKey;
    filters.keyword = physicalKey;
    filters.layout_mode = "force";
    if (res.data.nodes.length && res.data.edges.length) {
      state.value = "success";
    } else {
      emptyState();
    }
  } catch (err) {
    if (seq !== chainSeq) return;
    graphData.value = { nodes: [], edges: [] };
    graphMeta.value = null;
    const info = classifyGraphError(err);
    state.value = info.state;
    errorInfo.value = info;
    ElMessage.warning(info.description);
  } finally {
    if (seq === chainSeq) {
      loading.value = false;
    }
  }
}

async function globalSearch() {
  const query = locate.table.trim();
  if (!query) return ElMessage.warning("请输入表名、中文名、Schema 或五段物理键");
  try {
  let physicalKey = query.split("|").length === 5 ? query : "";
  if (!physicalKey) {
    const response = await searchGraphTables({
      q: query,
      system_code: filters.system_code || undefined,
      source_code: filters.source_code || undefined,
      schema: filters.schema || undefined,
      limit: 30
    });
    locate.search_results = response.data.items;
    if (response.data.items.length !== 1) {
      ElMessage.warning(response.data.items.length ? "存在多个同名资产，请从候选列表选择" : "未找到匹配资产");
      return;
    }
    physicalKey = response.data.items[0].physical_key;
  }
  locate.physical_key = physicalKey;
  const loaded = graphData.value.nodes.find(node => node.id === physicalKey);
  if (!loaded) {
    loading.value = true;
    try {
      // overview 节点形如 overview|system|HIS，并非 neighbors 接口要求的五段物理键。
      // 168 初版把它们作为 include 发送会稳定触发 422；即使后端放行，也会把表邻域
      // 叠在系统聚合图上。首次进入 explore 时应以纯表邻域替换，已有表邻域时才增量合并。
      const heldPhysicalKeys = graphData.value.nodes
        .map(node => node.id)
        .filter(id => id.split("|").length === 5);
      const response = await getGraphNeighbors({
        center_physical_key: physicalKey,
        depth: 1,
        direction: locate.direction,
        limit: filters.limit,
        include: heldPhysicalKeys
      });
      if (heldPhysicalKeys.length) {
        graphData.value = mergeExpansion(graphData.value, response.data, `search:${physicalKey}`, exploreState);
      } else {
        graphData.value = response.data;
        exploreState = createExploreState(response.data);
      }
      graphMeta.value = response.data.meta || graphMeta.value;
      applyGraphLoadPolicy(response.data);
    } finally {
      loading.value = false;
    }
  }
  selectedNode.value = graphData.value.nodes.find(node => node.id === physicalKey) || null;
  selectedEdge.value = null;
  selectedNodeId.value = physicalKey;
  centerTable.value = physicalKey;
  inspectorOpen.value = true;
  filters.keyword = physicalKey;
  await nextTick();
  // 171 T3 根因修复：画布聚焦是视觉增强，其失败（如 G6 异步渲染竞态）不是接口错误，
  // 单独隔离，避免搜索成功后误报"图谱接口请求失败"面板
  try {
    await graphRef.value?.focusNode?.(physicalKey);
  } catch {
    /* 聚焦失败不影响数据已加载的事实，静默降级 */
  }
  } catch (error) {
    const info = classifyGraphError(error);
    state.value = info.state;
    errorInfo.value = info;
    ElMessage.warning(info.state === "permission_error" ? "你没有查看关系图谱的权限，请联系管理员申请 asset.graph.view" : info.description);
  }
}

async function toggleNodeExpansion(node: GraphNode) {
  if (filters.view_mode !== "explore" || expansionPending.has(node.id)) return;
  if (exploreState.expanded.has(node.id)) {
    graphData.value = collapseExpansion(graphData.value, node.id, exploreState, [selectedNodeId.value, centerTable.value, ...(pathResult.value?.path || [])]);
    return;
  }
  expansionPending.add(node.id);
  try {
    const response = await getGraphNeighbors({
      center_physical_key: node.id,
      depth: 1,
      direction: locate.direction,
      limit: filters.limit,
      include: graphData.value.nodes.map(item => item.id)
    });
    graphData.value = mergeExpansion(graphData.value, response.data, node.id, exploreState);
    graphMeta.value = response.data.meta || graphMeta.value;
  } catch (error) {
    ElMessage.warning(extractErrorDetail(error, "邻域展开失败，当前画布已保留"));
  } finally {
    expansionPending.delete(node.id);
  }
}

function backToGlobal() {
  locate.table = "";
  locate.physical_key = "";
  locate.search_results = [];
  centerTable.value = "";
  fieldParentKey.value = "";
  selectedNodeId.value = "";
  const overviewMode = options.view_modes.find(item => item.code === "overview");
  if (overviewMode) {
    filters.view_mode = overviewMode.code;
    overviewLevel.value = "system";
    applyModeDefaults(overviewMode);
  }
  loadData();
}

function showSamplePass() {
  filters.validation_status = "sample_pass";
  filters.confidence = "A";
  filters.include_candidates = false;
  filters.include_dependencies = false;
  filters.show_review_layer = false;
  loadData();
}

function resetFilters() {
  overviewDowngraded = false; // 169 G2：手动重置恢复自动降级资格
  const overviewMode = options.view_modes.find(item => item.code === "overview") || options.view_modes.find(item => item.code === "table");
  filters.view_mode = overviewMode?.code || "overview";
  overviewLevel.value = "system";
  if (overviewMode) applyModeDefaults(overviewMode);
  filters.system_code = "";
  filters.source_code = "";
  filters.schema = "";
  filters.domain = "";
  filters.validation_status = overviewMode?.validation_status || "";
  filters.confidence = overviewMode?.confidence || "";
  filters.keyword = "";
  filters.limit = 120;
  filters.aggregate_groups = false;
  locate.table = "";
  locate.physical_key = "";
  locate.search_results = [];
  fieldParentKey.value = "";
  locate.depth = 2;
  locate.direction = "both";
  errorInfo.value = null;
  loadData();
}

function retryPage() {
  overviewDowngraded = false; // 169 G2：手动重试恢复自动降级资格
  errorInfo.value = null;
  loadData();
}

// 108号 P1-05：表详情跳转保留 system/source 物理来源上下文
function openTable(node: GraphNode) {
  const rawId = String(node.display_id || node.id || "");
  const parts = rawId ? rawId.split(".") : [];
  const schema = node.schema_name || parts[0] || "";
  const table = node.table_name || parts.slice(1).join(".");
  if (!schema || !table) {
    ElMessage.warning("该节点缺少 schema/table 信息，无法打开表详情");
    return;
  }
  const query: Record<string, string> = {};
  if (node.system_code) query.system_code = node.system_code;
  if (node.source_code) query.source_code = node.source_code;
  router.push({ path: `/asset/tables/${schema}/${table}`, query });
}

async function loadFieldGraph(node: GraphNode) {
  const parent = String(node.physical_key || node.id || "").trim();
  if (!parent) { ElMessage.warning("表节点缺少 physical_key，无法加载字段图谱"); return; }
  loading.value = true;
  state.value = "loading";
  try {
    const res = await getGraphOverview({ level: "field", parent_physical_key: parent, limit: 80 });
    graphData.value = res.data.data;
    graphMeta.value = graphData.value.meta || null;
    fieldParentKey.value = parent;
    overviewLevel.value = "field";
    filters.layout_mode = "radial";
    selectedNodeId.value = parent;
    centerTable.value = parent;
    inspectorOpen.value = false;
    state.value = graphData.value.nodes.length ? "success" : "empty";
  } catch (err) {
    const info = classifyGraphError(err); state.value = info.state; errorInfo.value = info;
  } finally { loading.value = false; }
}

async function goOverviewLevel(level: "system" | "source" | "schema" | "object") {
  overviewLevel.value = level === "source" ? "schema" : level;
  fieldParentKey.value = "";
  centerTable.value = "";
  selectedNodeId.value = "";
  inspectorOpen.value = false;
  if (level === "system") {
    filters.system_code = "";
    filters.source_code = "";
    filters.schema = "";
  } else if (level === "source" || level === "schema") {
    filters.source_code = "";
    filters.schema = "";
    overviewLevel.value = "schema";
  }
  filters.layout_mode = level === "object" ? "radial" : "grouped";
  await loadData();
}

function selectNode(node: GraphNode) {
  if (node.category === "field" || node.object_type === "column") {
    selectedNode.value = node; selectedNodeId.value = node.id; selectedEdge.value = null; inspectorOpen.value = true; return;
  }
  if (filters.view_mode === "overview") {
    if (node.category === "system" || (node.is_aggregate && !node.schema_name && !node.table_name)) {
      filters.system_code = node.system_code || "";
      filters.source_code = "";
      filters.schema = "";
      overviewLevel.value = "schema";
      filters.layout_mode = "grouped";
      void loadData();
      return;
    }
    if (node.category === "source") {
      filters.system_code = node.system_code || filters.system_code;
      filters.source_code = node.source_code || "";
      filters.schema = "";
      overviewLevel.value = "schema";
      filters.layout_mode = "grouped";
      void loadData();
      return;
    }
    if (node.category === "schema" || (node.is_aggregate && node.schema_name && !node.table_name)) {
      filters.system_code = node.system_code || filters.system_code;
      filters.schema = node.schema_name || "";
      overviewLevel.value = "object";
      filters.layout_mode = "grouped";
      void loadData();
      return;
    }
    if (node.table_name || node.category === "table" || node.object_type === "table" || node.object_type === "view") {
      void loadFieldGraph(node);
      return;
    }
  }
  selectedNode.value = node;
  selectedNodeId.value = node.id;
  selectedEdge.value = null;
  inspectorOpen.value = true;
}

function showEdge(edge: GraphEdge) {
  selectedEdge.value = edge;
  inspectorOpen.value = true;
}

// 108号 P1-06：G6 失败自动回退 SVG
function handleRenderError() {
  if (graphEngine.value !== "g6") return;
  graphEngine.value = "svg";
  renderKey.value += 1;
  ElMessage.warning("高级图引擎渲染失败，已自动切换到内置 SVG 图");
}

async function init() {
  state.value = "loading";
  const ok = await loadOptions();
  // options/graph 相互隔离：options 失败也尝试诊断与主图（主图仍会因缺 options 给出明确错误）
  void loadDiagnostics();
  if (ok) {
    if (filters.view_mode === "path") {
      const from = routeQueryText(route.query.from).trim();
      const to = routeQueryText(route.query.to).trim();
      if (from && to) {
        pathForm.from = from;
        pathForm.to = to;
        await doPathQuery();
      } else {
        state.value = "empty";
      }
    } else {
      // 146 E1：血缘等轻入口带 center 参数时直接展开中心表邻域。
      const center = routeQueryText(route.query.center).trim();
      if (center) {
        locate.physical_key = center;
        locate.table = center.split(".").slice(1).join(".") || center;
        await loadChain();
      } else {
        await loadData();
      }
    }
  } else if (!errorInfo.value) {
    state.value = "api_error";
    errorInfo.value = classifyGraphError(new Error("options failed"));
  }
}

onMounted(() => {
  void init();
});

onBeforeUnmount(() => {
  // 卸载时清理，避免实例泄漏（108号 测试 F 项）
});
</script>

<style scoped lang="scss">
.asset-graph-page {
  min-height: calc(100vh - 120px);
  padding: 20px;
  background: var(--re-page-bg);
}

.path-panel { margin-top: 12px; }
.engine-status { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
.engine-reason { font-size: 12px; color: var(--re-text-secondary); }
.path-form { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.path-select { width: 280px; }
.path-direction { width: 100px; }
.path-arrow { font-weight: 700; color: var(--primary-500); }
.path-status { margin-top: 12px; }

.graph-load-alert {
  margin-bottom: 12px;
  border-radius: var(--radius-base);
}
.graph-legend-filter { margin-bottom: 8px; }
.graph-workspace { display:flex; align-items:stretch; gap:10px; }
.graph-workspace .graph-wrap { flex:1; min-width:0; }

.graph-breadcrumb {
  display: flex;
  align-items: center;
  gap: 4px;
  margin: 0 0 8px;
  padding: 5px 10px;
  color: #475569;
  font-size: 13px;
  background: #fff;
  border: 1px solid #dbe3ef;
  border-radius: 8px;
}

.graph-breadcrumb-hint {
  margin-left: auto;
  color: #94a3b8;
  font-size: 12px;
}

.graph-wrap {
  min-height: calc(100vh - 280px);
  padding: 14px;
  overflow: hidden;
  /* 129号：知识图谱白底样式（参考图：浅色画布 + pastel 节点） */
  background:
    radial-gradient(circle at 82% 10%, rgb(14 165 233 / 6%), transparent 28%),
    linear-gradient(135deg, #ffffff 0%, #f8fafc 52%, #f1f5f9 100%);
  border: 1px solid #e2e8f0;
  border-radius: var(--radius-lg);
  box-shadow: 0 8px 24px rgb(15 23 42 / 8%);
}

@media (max-width: 1000px) {
  .graph-workspace { display:block; }
  .graph-workspace :deep(.inspector) { width:auto; min-width:0; margin-top:10px; }
}

.graph-wrap :deep(.el-loading-mask) {
  background: rgb(255 255 255 / 72%);
  backdrop-filter: blur(8px);
}

.graph-wrap :deep(.re-empty-state h3) {
  color: var(--el-text-color-primary);
}

.graph-wrap :deep(.re-empty-state p) {
  color: var(--el-text-color-secondary);
}

.graph-error-panel {
  padding: 48px 24px;
  background: var(--re-page-bg);
  border: 1px solid var(--border-light, #f1f5f9);
  border-radius: var(--radius-lg);
  text-align: center;
}

.graph-error-correlation {
  margin-top: 12px;
  color: var(--text-secondary, #64748b);
  font-size: 12px;
  font-family: monospace;
}

.graph-loading-page {
  padding: 32px;
}
</style>

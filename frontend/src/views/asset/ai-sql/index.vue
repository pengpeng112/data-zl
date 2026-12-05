<template>
  <div class="ai-sql-page">
    <RePageHeader :title="mode === 'copilot' ? '资产问答助手' : 'AI 写 SQL'"
      :subtitle="mode === 'copilot' ? '查表 · 寻径 · 问口径：本地知识引擎确定性回答，只读元数据，永不执行。' : '让院内模型依据已验证表关系生成只读 SQL；只生成、永不执行。'">
      <template #actions>
        <el-segmented v-model="mode" :options="MODE_OPTIONS" class="mode-switch" />
        <el-button v-perms="'asset.quality.ai.view'" @click="$router.push('/asset/ai-quality')">AI质量分析</el-button>
      </template>
    </RePageHeader>
    <section class="safety-banner">
      <strong>{{ systemCode }}{{ sourceCode ? ` · ${sourceCode}` : "" }}</strong>
      <span>{{ dialectLabel }}</span><span>只读 SELECT / CTE</span><span>正式关系证据</span><span>生成 SQL 永不执行</span>
    </section>
    <div v-if="mode === 'sql'" class="workbench">
      <el-card class="request-panel" shadow="never">
        <template #header><div class="title"><span>1. 描述取数需求</span><el-tag>{{ selectedTables.length }}/20 表</el-tag></div></template>
        <div class="system-row">
          <el-select v-model="systemCode" filterable class="system-select" placeholder="选择系统" @change="onSystemChange">
            <el-option v-for="s in systems" :key="s.system_code" :label="`${s.system_name_cn}（${s.system_code}）`" :value="s.system_code" />
          </el-select>
          <el-select v-if="sourceOptions.length > 1" v-model="sourceCode" class="source-select" placeholder="数据源" @change="onSourceChange">
            <el-option v-for="src in sourceOptions" :key="src" :label="src" :value="src" />
          </el-select>
        </div>
        <el-input v-model="question" type="textarea" :rows="5" maxlength="2000" show-word-limit placeholder="例如：按月统计住院人次，并关联出院方式；结果限制 100 行" />
        <div class="chips">
          <el-tag v-for="chip in SCENE_CHIPS" :key="chip" class="chip" effect="plain" @click="applyChip(chip)">{{ chip }}</el-tag>
        </div>
        <div class="section-label">2. 选择已登记表 <span class="opt-hint">（可留空智能选表）</span></div>
        <el-select v-model="selectedTables" multiple filterable remote reserve-keyword :remote-method="searchTables" :loading="tableLoading" placeholder="输入中文名、Schema 或表名搜索" class="table-select">
          <el-option v-for="row in tableOptions" :key="tableKey(row)" :label="`${row.table_name_cn || row.table_name} · ${row.schema_name}.${row.table_name}`" :value="`${row.schema_name}.${row.table_name}`" />
        </el-select>
        <div class="chips"><el-tag v-for="table in selectedTables" :key="table" closable @close="selectedTables = selectedTables.filter(item => item !== table)">{{ table }}</el-tag></div>
        <el-button v-perms="'ai.context.read'" class="action-btn" :loading="recommending" :disabled="question.trim().length < 2" @click="recommend">推荐表</el-button>
        <el-button v-perms="'ai.context.read'" class="action-btn" :loading="previewing" :disabled="question.trim().length < 2" @click="runPreview">预览上下文</el-button>
        <el-button v-perms="'ai.context.read'" type="primary" class="generate" :loading="generating" :disabled="question.trim().length < 2" @click="generate">
          3. {{ selectedTables.length ? "按已选表生成只读 SQL" : "智能选表并生成" }}
        </el-button>
        <el-checkbox v-model="allowRuleFallback" class="fallback-check">模型离线时自动降级本地规则模板</el-checkbox>
        <p class="hint">模型只收到脱敏需求、表字段、正式 JOIN 三要素和相关已确认值域，不接触患者明细。</p>
      </el-card>
      <el-card class="result-panel" shadow="never">
        <template #header>
          <div class="title"><span>生成结果</span>
            <div>
              <el-tag v-if="result" :type="riskBlocked ? 'danger' : 'success'">{{ riskBlocked ? "风险拦截" : "只读检查通过" }}</el-tag>
              <el-tag v-if="result" type="info" effect="plain">{{ result.dialect }}</el-tag>
              <el-tag v-if="ruleFallbackMode" type="warning" effect="dark">本地规则引擎</el-tag>
              <el-tag v-else-if="result?.engine_mode === 'hospital_llm'" type="success" effect="plain">院内模型</el-tag>
              <el-tag v-if="autoSelected" type="warning" effect="plain">智能选表</el-tag>
              <el-button v-if="result" size="small" :disabled="riskBlocked" @click="copySql">复制 SQL</el-button>
              <el-button v-if="result" size="small" type="primary" plain :disabled="actionsLocked" @click="handoffToQueryCenter">带入查询中心</el-button>
              <el-button v-if="result" size="small" plain :loading="savingDraft" :disabled="actionsLocked" @click="saveAsDraft">存为 AI 草稿</el-button>
            </div>
          </div>
        </template>
        <template v-if="result">
          <el-alert v-if="ruleFallbackMode" type="warning" :closable="false" show-icon class="fallback-banner"
            title="本地规则引擎模板（院内大模型未连接）"
            :description="result.degrade_note || '已由本地元数据规则引擎按正式 JOIN 与方言规范生成可编辑只读 SQL 模板'" />
          <el-input v-model="sqlDraft" type="textarea" :rows="10" class="sql-editor" spellcheck="false" @input="markDirty" />
          <div class="dirty-bar">
            <template v-if="sqlDirty"><el-tag type="warning">已修改，待重新检查</el-tag>
              <el-button size="small" type="primary" plain :loading="rechecking" @click="recheck">复检当前 SQL</el-button></template>
            <template v-else-if="recheckResult"><el-tag :type="recheckBlocked ? 'danger' : 'success'">{{ recheckBlocked ? "复检未通过" : "复检通过" }}</el-tag></template>
          </div>
          <div class="digest">
            <span>表 {{ result.context_digest.tables }}</span><span>关系 {{ result.context_digest.relations }}</span>
            <span>值域 {{ result.context_digest.value_domains }}</span><span>{{ result.context_digest.payload_bytes }} bytes</span>
          </div>
          <SqlRiskChecklist :items="riskItems" empty-text="未发现结构性风险项" />
          <div class="result-inspector">
            <SqlContextInspector
              :relations="result.context_details?.relations_detail || []"
              :value-domains="result.context_details?.value_domains_detail || []"
              :missing-requirements="[]" />
          </div>
          <div v-if="relatedRecipeCards.length" class="recipe-hints">
            <div class="recipe-hints-title">平台已有可复用标准资产（先复用现成认证口径，再手写 SQL）</div>
            <div v-for="card in relatedRecipeCards" :key="`${card.kind}-${card.id || card.query_code}`" class="recipe-chip" @click="jumpRecipe(card)">
              <el-tag size="small" :type="card.kind === 'query_asset' ? 'success' : 'primary'" effect="plain">
                {{ card.kind === "query_asset" ? "认证查询" : "关系配方" }}
              </el-tag>
              <span class="recipe-name">{{ card.title }}</span>
              <span class="recipe-sub">{{ recipeSubtitle(card) }}</span>
            </div>
          </div>
        </template>
        <template v-else-if="preview">
          <el-alert type="info" :closable="false" show-icon class="preview-banner"
            :title="`上下文预览（engine_mode=${preview.engine_mode}，未调用模型）`"
            :description="`表 ${preview.context_digest.tables} / 关系 ${preview.context_digest.relations} / 值域 ${preview.context_digest.value_domains} · ${preview.context_digest.payload_bytes} bytes`" />
          <el-alert v-if="preview.missing_requirements?.length" type="warning" :closable="false" show-icon class="preview-banner"
            title="骨架含 TODO，不可送审" :description="preview.missing_requirements.join('；')" />
          <pre v-if="preview.sql_skeleton" class="sql-code"><code>{{ preview.sql_skeleton }}</code></pre>
          <SqlContextInspector
            :relations="preview.context_details?.relations_detail || []"
            :value-domains="preview.context_details?.value_domains_detail || []"
            :missing-requirements="preview.missing_requirements || []" />
        </template>
        <el-empty v-else description="描述你的取数需求试试（推荐表 → 预览 → 生成）" />
      </el-card>
    </div>
    <el-card v-if="mode === 'copilot'" shadow="never">
      <ReAiCopilotInline
        :system-code="systemCode" :source-code="sourceCode"
        :context-table="copilotContextTable"
        @bring-sql="onCopilotBringSql" />
    </el-card>
    <el-card v-if="mode === 'sql' && recommendations.length" shadow="never" class="recommend-card">
      <template #header><span>推荐表（勾选加入选表）</span></template>
      <TableRecommendPanel :tables="recommendations" :picked-keys="selectedTables" :loading="recommending" @toggle="toggleRecommend" />
    </el-card>
    <el-card v-if="mode === 'sql'" shadow="never">
      <template #header><span>我的生成历史</span></template>
      <el-table :data="history" size="small">
        <el-table-column label="时间" width="170"><template #default="{ row }">{{ formatTime(row.called_at) }}</template></el-table-column>
        <el-table-column label="需求（脱敏摘要）" min-width="240"><template #default="{ row }">{{ row.request.question_summary }}</template></el-table-column>
        <el-table-column label="系统/方言" width="150"><template #default="{ row }">{{ row.request.system_code || "DATA_CENTER" }} · {{ row.request.dialect || "oracle" }}</template></el-table-column>
        <el-table-column label="选表" min-width="220"><template #default="{ row }">{{ (row.request.selected_tables || []).join("、") }}</template></el-table-column>
        <el-table-column prop="response_summary" label="结果" min-width="150" />
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button size="small" text type="primary" @click="reuseHistory(row)">回填重用</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import RePageHeader from "@/components/RePageHeader/index.vue";
import {
  generateAiSql, getAiSqlHistory, getSystemDialect, getTables, listSystems, previewAiSqlContext,
  proposeSql, recommendAiSqlTables, scanAiSqlRisk,
  type AiSqlGenerateResult, type AiSqlHistoryItem, type AiSqlPreviewResult, type AiSqlRecipeCard,
  type AiSqlRecommendTable, type AiSqlRiskItem, type TableBrief
} from "@/api/asset";
import { useQueryDraftHandoffStore } from "@/store/modules/queryDraftHandoff";
import { useRouter } from "vue-router";
import { extractErrorDetail } from "@/utils/errorMessage";
import { useRoute } from "vue-router";
import SqlRiskChecklist from "./components/SqlRiskChecklist.vue";
import ReAiCopilotInline from "./components/ReAiCopilotInline.vue";
import SqlContextInspector from "./components/SqlContextInspector.vue";
import TableRecommendPanel from "./components/TableRecommendPanel.vue";

const SCENE_CHIPS = ["离院方式分布", "急诊手术统计", "影像患者关联", "检验危急值限定", "门诊疾病谱前十", "住院费用分类"];
const MODE_OPTIONS = [
  { label: "SQL 智能编写", value: "sql" },
  { label: "查表 · 寻径 · 问口径", value: "copilot" }
];
const route = useRoute();
const mode = ref(route.query.mode === "copilot" ? "copilot" : "sql");
/** 跨页带参：tables/graph 页头 AI 按钮跳转 ?system=SYS&table=SCHEMA.TABLE 时带入问答焦点 */
const copilotContextTable = ref(typeof route.query.table === "string" ? route.query.table : "");

/** Copilot→SQL 交接：建议 JOIN 骨架与命中表进 SQL 面板（仅预填，不自动生成/执行） */
function onCopilotBringSql(payload: { sql: string; tables: string[] }) {
  mode.value = "sql";
  selectedTables.value = payload.tables.slice(0, 20);
  sqlDraft.value = payload.sql;
  sqlDirty.value = true; // 骨架含 TODO，标记待复检，禁送审
  recheckResult.value = null;
  ElMessage.success("JOIN 骨架已带入 SQL 编写（含 TODO，复检通过前不可送审）");
}

const router = useRouter();
const question = ref("");
const selectedTables = ref<string[]>([]);
const tableOptions = ref<TableBrief[]>([]);
const tableLoading = ref(false);
const generating = ref(false);
const recommending = ref(false);
const previewing = ref(false);
const rechecking = ref(false);
const result = ref<AiSqlGenerateResult | null>(null);
const preview = ref<AiSqlPreviewResult | null>(null);
const recommendations = ref<AiSqlRecommendTable[]>([]);
const history = ref<AiSqlHistoryItem[]>([]);
const sqlDraft = ref("");
const sqlDirty = ref(false);
const recheckResult = ref<{ safe: boolean; items: AiSqlRiskItem[] } | null>(null);

const systems = ref<{ system_code: string; system_name_cn: string }[]>([]);
const systemCode = ref("DATA_CENTER");
const sourceCode = ref<string | null>(null);
const sourceOptions = ref<string[]>([]);
/** F2：顶栏方言即时显示（切系统/源即查，不等待生成） */
const systemDialect = ref<{ system_code: string; dialect: string | null; dialect_origin?: string; sources: { source_code: string; db_type: string }[]; hint?: string | null } | null>(null);
const savingDraft = ref(false);
/** PKG-POLISH-2：全天候降级开关（默认开——模型不可用时走本地规则引擎模板） */
const allowRuleFallback = ref(true);
/** 请求序号：切换系统后旧请求迟到响应不得覆盖新状态 */
let requestSeq = 0;

const ruleFallbackMode = computed(() => result.value?.engine_mode === "deterministic_rule_fallback");
/** PKG-POLISH-2：命中的可复用标准资产（认证查询 + 关系配方），提示优先复用现成口径 */
const relatedRecipeCards = computed<AiSqlRecipeCard[]>(() => {
  const rr = result.value?.related_recipes;
  if (!rr) return [];
  return [...(rr.query_assets || []), ...(rr.relation_recipes || [])].slice(0, 6);
});
function recipeSubtitle(card: AiSqlRecipeCard): string {
  if (card.kind === "query_asset") return `编码 ${card.query_code || "-"} · v${card.version ?? "-"}${card.dialect ? ` · ${card.dialect}` : ""}`;
  return `${(card.primary_tables || []).slice(0, 3).join("、") || "—"}${card.join_count != null ? ` · ${card.join_count} 组 JOIN` : ""}`;
}
function jumpRecipe(card: AiSqlRecipeCard) {
  router.push(card.link || (card.kind === "query_asset" ? "/asset/queries" : "/asset/relation-recipes"));
}

const riskBlocked = computed(() => {
  if (recheckResult.value) return !recheckResult.value.safe;
  return Boolean(result.value?.risk?.blocked);
});
const riskItems = computed<AiSqlRiskItem[]>(() => {
  if (recheckResult.value) return recheckResult.value.items;
  if (result.value?.risk_items?.length) return result.value.risk_items;
  const flags = (result.value?.risk || {}) as Record<string, unknown>;
  const items: AiSqlRiskItem[] = [];
  if (Array.isArray(flags.dangerous_keywords))
    items.push({ code: "dangerous_keywords", severity: "error", title: "危险关键字", detail: String(flags.blocked) });
  if (flags.big_table_warning)
    items.push({ code: "big_table_warning", severity: "warning", title: "大表提示", detail: String(flags.big_table_warning) });
  if (flags.no_filter_warning)
    items.push({ code: "no_filter_warning", severity: "warning", title: "缺 WHERE", detail: String(flags.no_filter_warning) });
  return items;
});
const recheckBlocked = computed(() => Boolean(recheckResult.value && !recheckResult.value.safe));
/** PKG-POLISH-2：闭环解锁——SQL 被改后须复检，复检通过即可存草稿/带入查询中心
 * （旧逻辑 sqlDirty 恒禁用，导致“微调→复检→存草稿”链路在 UI 上走不通） */
const actionsLocked = computed(() => {
  if (riskBlocked.value) return true;
  if (!sqlDirty.value) return false;
  return !(recheckResult.value && recheckResult.value.safe);
});
const autoSelected = computed(() => Boolean(result.value?.auto_selected_tables?.length));
const dialectLabel = computed(() => {
  const d = result.value?.dialect || preview.value?.dialect || systemDialect.value?.dialect;
  if (!d) {
    if (systemDialect.value?.hint) return `方言待定：${systemDialect.value.hint}`;
    return "方言待解析";
  }
  const names: Record<string, string> = { oracle: "Oracle", postgres: "PostgreSQL/Vastbase", mysql: "MySQL", mssql: "SQL Server" };
  return names[d] || d;
});
const tableKey = (row: TableBrief) => `${row.system_code}|${row.source_code}|${row.schema_name}|${row.table_name}`;

function applyChip(chip: string) {
  question.value = question.value ? `${question.value}；${chip}` : chip;
}
function markDirty() {
  sqlDirty.value = sqlDraft.value !== (result.value?.sql || "");
  if (sqlDirty.value) recheckResult.value = null; // 旧绿勾失效
}
async function searchTables(keyword: string) {
  tableLoading.value = true;
  try {
    tableOptions.value = (await getTables({ keyword, system_code: systemCode.value, page: 1, page_size: 30 })).data.items || [];
  } catch (error) {
    ElMessage.error(extractErrorDetail(error, "表目录加载失败，请稍后重试"));
  } finally { tableLoading.value = false; }
}
async function loadSystems() {
  try {
    // 修复：listSystems 响应 data 是数组（无 .items 包装），旧写法永远读 undefined
    systems.value = ((await listSystems()).data || []) as unknown as { system_code: string; system_name_cn: string }[];
  } catch {
    systems.value = [{ system_code: "DATA_CENTER", system_name_cn: "数据中心" }];
  }
}
/** F2：查当前系统/源的方言，顶栏即时显示（多源歧义时展示提示，不猜） */
async function loadDialect() {
  try {
    systemDialect.value = (await getSystemDialect({ system_code: systemCode.value, source_code: sourceCode.value })).data || null;
  } catch {
    systemDialect.value = null;
  }
}
function resetResultState() {
  result.value = null;
  preview.value = null;
  recommendations.value = [];
  sqlDraft.value = "";
  sqlDirty.value = false;
  recheckResult.value = null;
}
function onSystemChange() {
  // 切系统立即清空全部下游状态；递增请求序号使旧响应失效
  requestSeq += 1;
  selectedTables.value = [];
  tableOptions.value = [];
  sourceCode.value = null;
  sourceOptions.value = [];
  resetResultState();
  searchTables("");
  loadDialect();
}
function onSourceChange() {
  requestSeq += 1;
  resetResultState();
  searchTables("");
  loadDialect();
}
function toggleRecommend(row: AiSqlRecommendTable) {
  const name = row.full_name;
  selectedTables.value = selectedTables.value.includes(name)
    ? selectedTables.value.filter(item => item !== name)
    : [...selectedTables.value, name].slice(0, 20);
}
async function recommend() {
  const seq = ++requestSeq;
  recommending.value = true;
  try {
    const resp = (await recommendAiSqlTables({
      question: question.value, system_code: systemCode.value,
      source_code: sourceCode.value, limit: 8
    })).data;
    if (seq !== requestSeq) return;
    recommendations.value = resp.recommended_tables || [];
    if (!recommendations.value.length) ElMessage.info("无推荐结果：请手动选表或补充关键词");
  } catch (error) {
    if (seq === requestSeq) ElMessage.error(extractErrorDetail(error, "推荐失败"));
  } finally {
    if (seq === requestSeq) recommending.value = false;
  }
}
async function runPreview() {
  const seq = ++requestSeq;
  previewing.value = true;
  try {
    const resp = (await previewAiSqlContext({
      question: question.value, system_code: systemCode.value,
      source_code: sourceCode.value, selected_tables: selectedTables.value
    })).data;
    if (seq !== requestSeq) return;
    preview.value = resp;
    result.value = null;
    sqlDraft.value = "";
    sqlDirty.value = false;
    recheckResult.value = null;
  } catch (error) {
    if (seq === requestSeq) ElMessage.error(extractErrorDetail(error, "预览失败"));
  } finally {
    if (seq === requestSeq) previewing.value = false;
  }
}
async function generate() {
  const seq = ++requestSeq;
  generating.value = true;
  try {
    const resp = (await generateAiSql({
      question: question.value, system_code: systemCode.value,
      source_code: sourceCode.value, selected_tables: selectedTables.value,
      allow_rule_fallback: allowRuleFallback.value
    })).data;
    if (seq !== requestSeq) return;
    result.value = resp;
    preview.value = null;
    sqlDraft.value = resp.sql;
    sqlDirty.value = false;
    recheckResult.value = null;
    await loadHistory();
    if (resp.engine_mode === "deterministic_rule_fallback") ElMessage.warning("院内模型未连接：已由本地规则引擎生成可编辑模板（复检通过后可存草稿）");
    else ElMessage.success("SQL 已生成，尚未执行");
  } catch (error) {
    if (seq === requestSeq) ElMessage.error(extractErrorDetail(error, "生成失败：模型不可用时可用“预览上下文”查看依据"));
  } finally {
    if (seq === requestSeq) generating.value = false;
  }
}
async function recheck() {
  if (!sqlDraft.value.trim()) return;
  rechecking.value = true;
  try {
    const dialect = result.value?.dialect;
    const resp = (await scanAiSqlRisk({
      sql_text: sqlDraft.value, dialect, system_code: systemCode.value, source_code: sourceCode.value
    })).data;
    recheckResult.value = { safe: Boolean(resp.safe_for_review), items: resp.risk_items || [] };
  } catch (error) {
    recheckResult.value = null;
    ElMessage.error(extractErrorDetail(error, "复检失败：不得以旧检查结果送审"));
  } finally { rechecking.value = false; }
}
async function copySql() {
  if (!sqlDraft.value) return;
  try { await navigator.clipboard.writeText(sqlDraft.value); ElMessage.success("SQL 已复制"); }
  catch { ElMessage.warning("剪贴板不可用，请手动复制"); }
}

// 186 Q3 + DAY2：带入查询中心仅预填不自动提交；交接实际系统/源/方言与当前（复检通过的）SQL
function handoffToQueryCenter() {
  if (!result.value?.sql) return;
  if (sqlDirty.value && !recheckResult.value?.safe) return;
  const store = useQueryDraftHandoffStore();
  const handoffId = store.stage({
    systemCode: systemCode.value,
    sourceCode: sourceCode.value,
    dialect: result.value.dialect,
    sqlText: sqlDirty.value ? sqlDraft.value : result.value.sql,
    questionSummary: question.value.slice(0, 200),
    selectedTables: (result.value.selected_tables || selectedTables.value).slice(),
    contextDigest: (result.value.context_digest ?? {}) as Record<string, unknown>,
    risk: (recheckResult.value ? { safe: recheckResult.value.safe, items: recheckResult.value.items } : result.value.risk ?? {}) as Record<string, unknown>
  });
  router.push({ path: "/asset/queries", query: { tab: "list", handoff: handoffId } });
}
/** F2：把当前（检查通过的）SQL 存为 AI 草稿，走人工审核通道；本动作只落草稿，不触发运行 */
async function saveAsDraft() {
  if (!sqlDraft.value.trim()) return;
  savingDraft.value = true;
  try {
    const resp = (await proposeSql({
      title: question.value.trim().slice(0, 80) || "AI 生成 SQL",
      sql_text: sqlDraft.value,
      purpose: "AI 写 SQL 生成；经人工审核后执行"
    })).data;
    ElMessage.success(`已存为 AI 草稿 #${resp.draft_id}：${resp.warning || "需人工审核后执行"}`);
  } catch (error) {
    ElMessage.error(extractErrorDetail(error, "存草稿失败"));
  } finally { savingDraft.value = false; }
}
/** F2：历史回填重用——把该次需求的系统/摘要/选表带回面板，可继续推荐/预览/生成 */
function reuseHistory(row: AiSqlHistoryItem) {
  const sys = row.request.system_code || "DATA_CENTER";
  if (sys !== systemCode.value) {
    systemCode.value = sys;
    onSystemChange();
  } else {
    resetResultState();
  }
  question.value = row.request.question_summary || "";
  selectedTables.value = (row.request.selected_tables || []).slice(0, 20);
  mode.value = "sql";
  ElMessage.success("已回填需求与选表，可直接推荐 / 预览 / 生成");
}
async function loadHistory() {
  try { history.value = (await getAiSqlHistory({ page: 1, page_size: 20 })).data.items || []; }
  catch (error) { ElMessage.error(extractErrorDetail(error, "生成历史加载失败")); }
}
function formatTime(value?: string | null) { return value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "-"; }
onMounted(async () => {
  // 跨页带参：?system=SYS 定位系统；?table=SCHEMA.TABLE 作为问答焦点传给 Copilot
  const qSystem = typeof route.query.system === "string" ? route.query.system.trim() : "";
  if (qSystem) systemCode.value = qSystem;
  await Promise.all([searchTables(""), loadHistory(), loadSystems(), loadDialect()]);
});
</script>

<style scoped>
.ai-sql-page { padding: 4px 4px 24px; }
.sql-code { max-height: 480px; overflow: auto; margin: 0 0 12px; padding: 14px; border-radius: 10px; background: #101827; color: #d8e6ff; font-family: monospace; white-space: pre-wrap; }
.safety-banner, .title, .digest { display: flex; align-items: center; gap: 12px; }
.safety-banner { flex-wrap: wrap; margin-bottom: 14px; padding: 14px 18px; border: 1px solid var(--el-color-primary-light-7); border-radius: 12px; background: var(--el-color-primary-light-9); }
.workbench { display: grid; grid-template-columns: minmax(360px, .9fr) minmax(0, 1.1fr); gap: 14px; margin-bottom: 14px; }
.title { justify-content: space-between; }
.system-row { display: flex; gap: 8px; margin-bottom: 10px; }
.system-select { flex: 1; }
.section-label { margin: 14px 0 8px; font-weight: 600; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; min-height: 30px; margin: 10px 0; }
.chip { cursor: pointer; }
.table-select { width: 100%; }
.action-btn { width: 32%; }
.generate { width: 100%; margin-top: 8px; border: 0; }
.result-inspector { margin-top: 14px; }
.fallback-check { margin-top: 10px; }
.fallback-banner { margin-bottom: 12px; }
.recipe-hints { margin-top: 14px; padding: 10px 12px; border: 1px dashed var(--el-color-success-light-5); border-radius: 10px; background: var(--el-color-success-light-9); }
.recipe-hints-title { margin-bottom: 8px; font-weight: 600; font-size: 13px; color: var(--el-text-color-primary); }
.recipe-chip { display: flex; align-items: center; gap: 8px; padding: 6px 8px; margin-bottom: 4px; border-radius: 8px; background: var(--el-bg-color); cursor: pointer; transition: box-shadow .2s; }
.recipe-chip:hover { box-shadow: 0 0 0 1px var(--el-color-primary-light-5) inset; }
.recipe-name { font-weight: 600; font-size: 13px; }
.recipe-sub { color: var(--el-text-color-secondary); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hint { color: var(--el-text-color-secondary); font-size: 12px; }
@media (max-width: 1280px) { .workbench { grid-template-columns: 1fr; } }
</style>

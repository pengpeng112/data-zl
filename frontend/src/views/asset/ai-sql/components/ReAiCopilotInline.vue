<template>
  <div class="copilot-inline">
    <el-tag v-if="contextTable" type="warning" effect="plain" class="ctx-tag">问答焦点：{{ contextTable }}</el-tag>
    <div class="q-row">
      <el-input v-model="question" type="textarea" :rows="3" maxlength="2000" show-word-limit
        placeholder="例如：离院方式用什么表？病案首页和检查主记录怎么关联？检验危急值字段是什么？" />
      <div class="chips">
        <el-tag v-for="chip in CHIPS" :key="chip" class="chip" effect="plain" @click="question = chip; ask()">{{ chip }}</el-tag>
      </div>
      <div class="actions">
        <el-button type="primary" :loading="loading" :disabled="question.trim().length < 2" @click="ask">提问</el-button>
        <span v-if="dialectBadge" class="dialect-badge">{{ dialectBadge }}</span>
        <el-button v-if="result?.join_sql_snippet" type="primary" plain @click="emit('bring-sql', { sql: result.join_sql_snippet, tables: result.matched_tables.map(t => t.full_name).slice(0, 20) })">
          带入 SQL 编写
        </el-button>
      </div>
    </div>
    <!-- F2：精准双表关联寻径器——显式指定两张表，查最短正式路径（走只读 get_path 工具，永不执行） -->
    <div class="pathfinder">
      <div class="pf-title">精准双表关联寻径器 <span class="pf-hint">（可选：指定两张表查最短关联路径；含 candidate 时结果不作业务真值）</span></div>
      <div class="pf-row">
        <el-select v-model="fromTable" filterable remote reserve-keyword clearable :remote-method="searchTables" :loading="pfLoading"
          placeholder="起点表（输入中文名 / 表名搜索）" class="pf-select">
          <el-option v-for="row in pfOptions" :key="tableKey(row)" :label="`${row.table_name_cn || row.table_name} · ${row.schema_name}.${row.table_name}`" :value="`${row.schema_name}.${row.table_name}`" />
        </el-select>
        <span class="pf-arrow">↔</span>
        <el-select v-model="toTable" filterable remote reserve-keyword clearable :remote-method="searchTables" :loading="pfLoading"
          placeholder="终点表（输入中文名 / 表名搜索）" class="pf-select">
          <el-option v-for="row in pfOptions" :key="tableKey(row)" :label="`${row.table_name_cn || row.table_name} · ${row.schema_name}.${row.table_name}`" :value="`${row.schema_name}.${row.table_name}`" />
        </el-select>
        <el-switch v-model="includeCandidate" active-text="含 candidate" />
        <el-button type="primary" plain :loading="pfSearching" :disabled="!fromTable || !toTable || fromTable === toTable" @click="findPath">查找最短路径</el-button>
      </div>
      <template v-if="pfResult">
        <el-alert v-if="!pfResult.found" type="warning" :closable="false" show-icon class="pf-alert"
          :title="`未找到${includeCandidate ? '' : '正式'}关联路径：${fromTable} ↔ ${toTable}`"
          :description="pfResult.note || '两表之间暂无可用关系边；可勾选“含 candidate”查看候选，或到关系治理中补充正式关系。'" />
        <template v-else>
          <div class="pf-found">
            <el-tag type="success" effect="plain">最短 {{ pfResult.hops }} 跳</el-tag>
            <el-tag v-if="pfResult.layer" size="small" effect="plain">{{ pfResult.layer }}</el-tag>
            <span class="pf-note">{{ pfResult.note || `已找到 ${pfResult.path_count} 条等长最短路径` }}</span>
          </div>
          <div v-for="(path, pi) in pfResult.paths" :key="pi" class="path-chain">
            <template v-for="(hop, hi) in path" :key="hi">
              <div class="hop-node"><code>{{ hop.from_table }}</code></div>
              <div class="hop-edge" :class="{ warn: !hop.edge_usable }">
                {{ (hop.from_columns || []).join("+") }} ↔ {{ (hop.to_columns || []).join("+") }}
                <span v-if="!hop.edge_usable">（列不全，仅证据）</span>
              </div>
            </template>
            <div class="hop-node"><code>{{ path[path.length - 1]?.to_table }}</code></div>
            <div v-if="pfResult.layer === 'mixed'" class="cand-warn">含 candidate 边：不作业务真值，SQL 生效需正式关系</div>
          </div>
        </template>
      </template>
    </div>
    <el-alert v-if="result?.degrade_note" type="info" :closable="false" show-icon class="degrade" :title="result.degrade_note" />
    <template v-if="result">
      <div class="md" v-html="renderedAnswer"></div>
      <div v-if="result.context_table" class="ctx-line">
        <el-tag size="small" type="warning" effect="plain">问答焦点：{{ result.context_table }}</el-tag>
        <span v-if="(result.context_neighbors || []).length" class="ctx-nei">
          直接关联表：{{ (result.context_neighbors || []).map(n => n.table).join("、") }}
        </span>
      </div>
      <div v-if="result.join_sql_snippet" class="snippet">
        <div class="snippet-head"><span>JOIN 骨架（仅供预览，含 TODO 不可送审）</span>
          <el-button size="small" @click="copySnippet">复制</el-button>
        </div>
        <pre class="snippet-code"><code>{{ result.join_sql_snippet }}</code></pre>
      </div>
      <el-tabs v-model="activeTab" class="tabs">
        <el-tab-pane :label="`命中表（${result.matched_tables.length}）`" name="tables">
          <div v-for="t in result.matched_tables" :key="t.full_name" class="hit-row">
            <code>{{ t.full_name }}</code>
            <el-tag v-if="t.table_name_cn" size="small" effect="plain">{{ t.table_name_cn }}</el-tag>
            <span class="score">{{ t.score }} 分</span>
            <el-button size="small" text type="primary" @click="gotoTableDetail(t.full_name)">查看表详情</el-button>
          </div>
          <el-empty v-if="!result.matched_tables.length" description="未命中表" :image-size="60" />
        </el-tab-pane>
        <el-tab-pane :label="`关联路径（${result.join_paths.length}）`" name="paths">
          <div v-for="(p, idx) in result.join_paths" :key="idx" class="path-chain">
            <template v-for="(hop, hi) in p.paths[0] || []" :key="hi">
              <div class="hop-node"><code>{{ hop.from_table }}</code></div>
              <div class="hop-edge" :class="{ warn: !hop.edge_usable }">
                {{ hop.from_columns.join('+') }} ↔ {{ hop.to_columns.join('+') }}
                <span v-if="!hop.edge_usable">（列不全，仅证据）</span>
              </div>
            </template>
            <div class="hop-node"><code>{{ p.paths[0]?.[p.paths[0].length - 1]?.to_table }}</code></div>
            <div v-if="p.layer === 'mixed'" class="cand-warn">含 candidate 边：不作业务真值，SQL 生效需正式关系</div>
          </div>
          <el-empty v-if="!result.join_paths.length" description="无正式关联路径" :image-size="60" />
        </el-tab-pane>
        <el-tab-pane name="pitfalls">
          <template #label>
            <span>本院避坑提示</span><span v-if="(result.pitfalls || []).length" class="pit-badge">{{ (result.pitfalls || []).length }}</span>
          </template>
          <div v-for="(pf, i) in result.pitfalls || []" :key="i" class="pitfall-item">
            <div class="pitfall-title">⚠ {{ pf.title }}</div>
            <div class="pitfall-detail">{{ pf.detail }}</div>
            <div class="pitfall-basis">依据：{{ (pf.matched_by || []).join("、") }}</div>
          </div>
          <el-empty v-if="!(result.pitfalls || []).length" description="本次问题未命中本院避坑知识" :image-size="60" />
        </el-tab-pane>
        <el-tab-pane :label="`值域（${result.value_domains.length}）`" name="domains">
          <div v-for="(vd, i) in result.value_domains.slice(0, 40)" :key="i" class="vd-line">
            <code>{{ vd.schema_name }}.{{ vd.table_name }}.{{ vd.column_name }} = {{ vd.code }}</code>
            <span class="vd-mean">{{ vd.meaning }}</span>
          </div>
          <el-empty v-if="!result.value_domains.length" description="无 confirmed 值域" :image-size="60" />
        </el-tab-pane>
        <el-tab-pane :label="`配方（${result.recipes.length}）`" name="recipes">
          <div v-for="rcp in result.recipes" :key="rcp.query_code" class="hit-row">
            <code>{{ rcp.query_code }}</code> {{ rcp.title }}
            <el-tag size="small" type="info" effect="plain">v{{ rcp.version }} · {{ rcp.dialect }}</el-tag>
          </div>
          <el-empty v-if="!result.recipes.length" description="无相关已授权查询配方" :image-size="60" />
        </el-tab-pane>
      </el-tabs>
      <div v-if="result.suggested_questions.length" class="suggestions">
        <span class="sug-label">追问：</span>
        <el-tag v-for="sq in result.suggested_questions" :key="sq" class="chip" effect="plain" @click="question = sq; ask()">{{ sq }}</el-tag>
      </div>
    </template>
    <el-empty v-else-if="!loading" description="输入业务问题：查表、找两表关联路径、问字段口径" :image-size="70" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { useRouter } from "vue-router";
import { askAsset, dispatchAiTool, getSystemDialect, getTables, type AiAskAssetResult, type TableBrief } from "@/api/asset";
import { extractErrorDetail } from "@/utils/errorMessage";

const CHIPS = ["离院方式用什么表", "病案首页和检查主记录怎么关联", "检验危急值字段"];

const props = defineProps<{
  systemCode: string;
  sourceCode?: string | null;
  /** F2：问答焦点表（SCHEMA.TABLE），来自表详情页抽屉或跨页带参 */
  contextTable?: string | null;
  /** PKG-POLISH-1：打开即自动速览——预填寻径起点表并自动发一次围绕焦点表的轻量问答 */
  autoBriefOnContext?: boolean;
}>();
const emit = defineEmits<{ (e: "bring-sql", payload: { sql: string; tables: string[] }): void }>();

const router = useRouter();
const question = ref("");
const loading = ref(false);
const result = ref<AiAskAssetResult | null>(null);
const activeTab = ref("tables");
let requestSeq = 0;

// F2：精准双表寻径器状态（走只读 get_path 工具分发，与问答互不干扰）
const fromTable = ref("");
const toTable = ref("");
const includeCandidate = ref(false);
const pfOptions = ref<TableBrief[]>([]);
const pfLoading = ref(false);
const pfSearching = ref(false);
const pfResult = ref<{ found: boolean; paths: { from_table: string; to_table: string; from_columns: string[]; to_columns: string[]; edge_usable?: boolean }[][]; hops: number; path_count?: number; layer?: string | null; note?: string | null } | null>(null);

/** F2：方言徽标（挂载与系统/源变化时即时查询，不等生成） */
const dialectBadge = ref("");
const tableKey = (row: TableBrief) => `${row.system_code}|${row.source_code}|${row.schema_name}|${row.table_name}`;

async function loadDialectBadge() {
  try {
    const info = (await getSystemDialect({ system_code: props.systemCode, source_code: props.sourceCode || undefined })).data;
    if (info?.dialect) {
      const names: Record<string, string> = { oracle: "Oracle", postgres: "PostgreSQL/Vastbase", mysql: "MySQL", mssql: "SQL Server" };
      dialectBadge.value = names[info.dialect] || info.dialect;
    } else {
      dialectBadge.value = info?.hint ? "方言待定" : "";
    }
  } catch { dialectBadge.value = ""; }
}
watch(() => [props.systemCode, props.sourceCode], loadDialectBadge, { immediate: true });

/** PKG-POLISH-1：自动速览（Auto-Brief on Open）——焦点表就绪即：
 * ① 双表寻径器起点表自动预填为当前表（用户只选终点表即可秒查路径）；
 * ② 若尚未提问，自动触发一次围绕焦点表的轻量速览问答，告别空白抽屉。
 * 同一焦点表只触发一次；用户已先行提问则不打扰。 */
let autoBriefDoneFor = "";
watch(
  () => [props.contextTable, props.autoBriefOnContext] as const,
  ([ctx, auto]) => {
    if (!auto || !ctx || ctx === autoBriefDoneFor) return;
    autoBriefDoneFor = ctx;
    fromTable.value = ctx;
    if (!question.value.trim() && !result.value && !loading.value) {
      question.value = `请梳理表 ${ctx} 的核心用途、直接关联表、已确认值域与本院使用避坑要点`;
      ask();
    }
  },
  { immediate: true }
);

/** Markdown 安全渲染：转义 HTML，仅放开白名单标签；无链接/脚本/事件 */
const renderedAnswer = computed(() => {
  const md = result.value?.answer_markdown || "";
  const esc = md.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return esc
    .replace(/^### (.+)$/gm, "<h4>$1</h4>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/^- (.+)$/gm, "<div class='md-li'>• $1</div>")
    .replace(/^&gt; (.+)$/gm, "<div class='md-quote'>$1</div>")
    .replace(/\n{2,}/g, "<br/>");
});

async function ask() {
  const seq = ++requestSeq;
  loading.value = true;
  try {
    const resp = (await askAsset({
      question: question.value, system_code: props.systemCode,
      source_code: props.sourceCode || undefined,
      context_table: props.contextTable || undefined
    })).data;
    if (seq !== requestSeq) return;
    result.value = resp;
  } catch (error) {
    if (seq === requestSeq) ElMessage.error(extractErrorDetail(error, "问答失败"));
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

async function searchTables(keyword: string) {
  pfLoading.value = true;
  try {
    pfOptions.value = (await getTables({ keyword, system_code: props.systemCode, page: 1, page_size: 30 })).data.items || [];
  } catch {
    pfOptions.value = [];
  } finally { pfLoading.value = false; }
}

/** F2：显式双表寻径——只读 get_path 工具，BFS 最短路径；含 candidate 时提示不作真值 */
async function findPath() {
  if (!fromTable.value || !toTable.value) return;
  pfSearching.value = true;
  try {
    const resp = (await dispatchAiTool({
      tool_name: "get_path",
      params: { from_table: fromTable.value, to_table: toTable.value, include_candidate: includeCandidate.value, system_code: props.systemCode }
    })).data;
    const r = resp.result as unknown as typeof pfResult.value;
    pfResult.value = r || null;
    if (!pfResult.value?.found) ElMessage.warning("两表间未找到关联路径，可勾选含 candidate 再试");
  } catch (error) {
    pfResult.value = null;
    ElMessage.error(extractErrorDetail(error, "寻径失败"));
  } finally { pfSearching.value = false; }
}

/** F2：命中表跳表详情（SCHEMA.TABLE 解析为路由参数；表详情页内嵌时同样可跳转） */
function gotoTableDetail(fullName: string) {
  const parts = String(fullName || "").split(".");
  if (parts.length < 2) { ElMessage.warning("表名不含 Schema，无法定位详情页"); return; }
  router.push(`/asset/tables/${encodeURIComponent(parts[0])}/${encodeURIComponent(parts[1])}`);
}

async function copySnippet() {
  if (!result.value?.join_sql_snippet) return;
  try { await navigator.clipboard.writeText(result.value.join_sql_snippet); ElMessage.success("已复制"); }
  catch { ElMessage.warning("剪贴板不可用"); }
}
</script>

<style scoped>
.copilot-inline, .q-row, .chips, .actions, .suggestions { display: flex; flex-direction: column; gap: 8px; }
.chips, .actions, .suggestions { flex-direction: row; flex-wrap: wrap; align-items: center; }
.chip { cursor: pointer; }
.ctx-tag { align-self: flex-start; }
.ctx-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; }
.ctx-nei { color: var(--el-text-color-secondary); font-size: 12px; }
.dialect-badge { padding: 2px 10px; border: 1px solid var(--el-border-color-lighter); border-radius: 12px; background: var(--el-fill-color-light); color: var(--el-text-color-secondary); font-size: 12px; }
.pathfinder { display: flex; flex-direction: column; gap: 8px; margin-top: 4px; padding: 12px 14px; border: 1px solid var(--el-border-color-lighter); border-radius: 8px; background: var(--el-fill-color-lighter); }
.pf-title { font-weight: 600; font-size: 13px; }
.pf-hint { color: var(--el-text-color-secondary); font-size: 12px; font-weight: 400; }
.pf-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pf-select { flex: 1 1 220px; min-width: 200px; }
.pf-arrow { color: var(--el-text-color-secondary); }
.pf-alert { margin-top: 4px; }
.pf-found { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 4px; }
.pf-note { color: var(--el-text-color-secondary); font-size: 12px; }
.pit-badge { margin-left: 4px; padding: 0 6px; min-height: 16px; border-radius: 8px; background: var(--el-color-warning); color: #fff; font-size: 11px; line-height: 16px; }
.pitfall-item { padding: 8px 0; border-bottom: 1px dashed var(--el-border-color-lighter); }
.pitfall-title { color: var(--el-color-warning); font-weight: 600; }
.pitfall-detail { margin: 4px 0; color: var(--el-text-color-primary); font-size: 13px; }
.pitfall-basis { color: var(--el-text-color-secondary); font-size: 12px; }
.md :deep(.md-quote) { padding: 8px 10px; margin-top: 10px; border-radius: 6px; background: var(--el-fill-color-light); color: var(--el-text-color-secondary); font-size: 12px; }
.md :deep(code) { padding: 1px 5px; border-radius: 4px; background: var(--el-fill-color); font-family: monospace; }
.snippet { border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.snippet-head { display: flex; align-items: center; justify-content: space-between; padding: 6px 10px; background: var(--el-fill-color-light); }
.snippet-code { max-height: 200px; overflow: auto; margin: 0; padding: 10px; background: #101827; color: #d8e6ff; font-family: monospace; font-size: 12px; white-space: pre-wrap; }
.hit-row, .vd-line, .path-chain { padding: 6px 0; border-bottom: 1px dashed var(--el-border-color-lighter); }
.hit-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.hop-edge { padding: 2px 0 2px 16px; }
.hop-edge.warn { color: var(--el-color-warning); }
.cand-warn { padding: 4px 0; color: var(--el-color-warning); font-size: 12px; }
</style>

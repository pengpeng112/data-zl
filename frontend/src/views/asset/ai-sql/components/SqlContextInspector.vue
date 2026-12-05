<template>
  <div class="inspector">
    <el-tabs v-model="activeTab">
      <el-tab-pane :label="`JOIN 关系（${relations.length}）`" name="relations">
        <template v-if="relations.length">
          <div v-for="rel in relations" :key="relKey(rel)" class="join-card">
            <div class="join-line">
              <span class="join-table">{{ rel.from_table }}</span>
              <el-tag size="small" type="success" effect="plain">{{ rel.cardinality || "1:N" }}</el-tag>
              <span class="join-table">{{ rel.to_table }}</span>
            </div>
            <div class="join-cols">
              <code>{{ rel.from_columns.join(" + ") }}</code>
              <span>↔</span>
              <code>{{ rel.to_columns.join(" + ") }}</code>
            </div>
            <div class="join-cond"><code>{{ rel.join_condition }}</code></div>
          </div>
        </template>
        <el-empty v-else description="无正式 JOIN 关系注入" :image-size="60" />
      </el-tab-pane>
      <el-tab-pane :label="`值域（${valueDomains.length}）`" name="domains">
        <template v-if="valueDomains.length">
          <div v-for="(vd, idx) in valueDomains.slice(0, 50)" :key="idx" class="vd-row">
            <code class="vd-key">{{ vdLabel(vd) }}</code>
            <span class="vd-meta">{{ vdMeta(vd) }}</span>
          </div>
          <div v-if="valueDomains.length > 50" class="vd-more">仅显示前 50 条 / 共 {{ valueDomains.length }} 条</div>
        </template>
        <el-empty v-else description="无 confirmed 值域注入（pending/冲突值不作为权威）" :image-size="60" />
      </el-tab-pane>
      <el-tab-pane name="pitfalls">
        <template #label>
          <span>医院坑位与缺失</span><span v-if="pitfallWarnings.length" class="pit-count">{{ pitfallWarnings.length }}</span>
        </template>
        <!-- F2：本院避坑知识（按需求关键词命中，依据可追溯） -->
        <div v-for="(pf, idx) in pitfallWarnings" :key="`pf-${idx}`" class="pitfall-item">
          <div class="pitfall-title">⚠ {{ pf.title }}</div>
          <div class="pitfall-detail">{{ pf.detail }}</div>
          <div class="pitfall-basis">依据：{{ (pf.matched_by || []).join("、") }}</div>
        </div>
        <el-empty v-if="pitfallWarnings.length" description="以上为本院口径避坑提示，生成与送审前请逐条核对" :image-size="40" />
        <el-alert
          v-for="(m, idx) in missingRequirements" :key="`mr-${idx}`"
          :title="m" type="warning" :closable="false" show-icon class="pitfall-alert" />
        <el-empty v-if="!missingRequirements.length && !pitfallWarnings.length" description="预检未发现缺失项；生成前仍以实际风险扫描为准" :image-size="60" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import type { AiSqlContextRelationDetail } from "@/api/asset";

const props = defineProps<{
  relations: AiSqlContextRelationDetail[];
  valueDomains: Record<string, unknown>[];
  missingRequirements: string[];
  /** F2：本院避坑提示（Copilot/生成链命中的口径知识，分层展示在坑位 Tab） */
  pitfallWarnings?: { title: string; detail: string; matched_by?: string[] }[];
}>();
const activeTab = ref("relations");
const pitfallWarnings = computed(() => props.pitfallWarnings || []);

function relKey(rel: AiSqlContextRelationDetail) {
  return `${rel.from_table}->${rel.to_table}:${(rel.from_columns || []).join("+")}`;
}
function vdLabel(vd: Record<string, unknown>) {
  const schema = String(vd.schema_name ?? "");
  const table = String(vd.table_name ?? "");
  const column = String(vd.column_name ?? "");
  const code = String(vd.code ?? "");
  const meaning = String(vd.meaning ?? "");
  return `${schema}.${table}.${column} = ${code}（${meaning}）`;
}
function vdMeta(vd: Record<string, unknown>) {
  return `状态 ${String(vd.status ?? "")} · v${String(vd.version_no ?? "?")}`;
}
</script>

<style scoped>
.join-card { padding: 8px 10px; margin-bottom: 8px; border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.join-line { display: flex; align-items: center; gap: 8px; }
.join-table { font-family: monospace; font-weight: 600; }
.join-cols { display: flex; align-items: center; gap: 8px; margin-top: 4px; }
.join-cond { margin-top: 4px; color: var(--el-text-color-secondary); font-size: 12px; overflow-wrap: anywhere; }
.vd-row { display: flex; align-items: baseline; gap: 10px; padding: 3px 0; border-bottom: 1px dashed var(--el-border-color-lighter); }
.vd-key { font-size: 12px; overflow-wrap: anywhere; }
.vd-meta { margin-left: auto; color: var(--el-text-color-secondary); font-size: 12px; white-space: nowrap; }
.vd-more { margin-top: 8px; color: var(--el-text-color-secondary); font-size: 12px; }
.pitfall-alert { margin-bottom: 8px; }
.pitfall-item { padding: 8px 10px; margin-bottom: 8px; border: 1px solid var(--el-color-warning-light-7); border-radius: 8px; background: var(--el-color-warning-light-9); }
.pitfall-title { color: var(--el-color-warning); font-weight: 600; }
.pitfall-detail { margin: 4px 0; font-size: 13px; }
.pitfall-basis { color: var(--el-text-color-secondary); font-size: 12px; }
.pit-count { margin-left: 4px; padding: 0 6px; min-height: 16px; border-radius: 8px; background: var(--el-color-warning); color: #fff; font-size: 11px; line-height: 16px; }
</style>

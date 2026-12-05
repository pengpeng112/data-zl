<template>
  <div class="risk-checklist">
    <template v-if="items.length">
      <div v-for="item in items" :key="item.code + item.title" class="risk-row" :class="`sev-${item.severity}`">
        <el-tag :type="severityTag(item.severity)" size="small" effect="dark">{{ severityLabel(item.severity) }}</el-tag>
        <div class="risk-body">
          <div class="risk-title">{{ item.title }}<span class="risk-code">{{ item.code }}</span></div>
          <div class="risk-detail">{{ item.detail }}</div>
        </div>
      </div>
    </template>
    <el-empty v-else :description="emptyText" :image-size="60" />
  </div>
</template>

<script setup lang="ts">
import type { AiSqlRiskItem } from "@/api/asset";

withDefaults(
  defineProps<{ items: AiSqlRiskItem[]; emptyText?: string }>(),
  { emptyText: "未发现结构性风险项" }
);

function severityTag(sev: string) {
  if (sev === "error") return "danger";
  if (sev === "warning") return "warning";
  return "info";
}
function severityLabel(sev: string) {
  if (sev === "error") return "阻断";
  if (sev === "warning") return "提示";
  return "通过";
}
</script>

<style scoped>
.risk-checklist { display: flex; flex-direction: column; gap: 8px; }
.risk-row { display: flex; align-items: flex-start; gap: 10px; padding: 8px 10px; border-radius: 8px; background: var(--el-fill-color-light); }
.risk-row.sev-error { background: var(--el-color-danger-light-9); }
.risk-row.sev-warning { background: var(--el-color-warning-light-9); }
.risk-body { min-width: 0; }
.risk-title { font-weight: 600; }
.risk-code { margin-left: 8px; color: var(--el-text-color-secondary); font-size: 12px; font-family: monospace; }
.risk-detail { margin-top: 2px; color: var(--el-text-color-regular); font-size: 12px; word-break: break-all; }
</style>

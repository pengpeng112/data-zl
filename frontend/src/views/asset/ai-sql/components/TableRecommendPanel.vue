<template>
  <div class="recommend-panel">
    <div class="panel-toolbar">
      <span class="hint">按问题相关性推荐（score 可追溯，非“正确率”）</span>
      <el-button size="small" :loading="loading" @click="emit('refresh')">重新推荐</el-button>
    </div>
    <template v-if="tables.length">
      <div v-for="row in tables" :key="row.object_key" class="rec-card" :class="{ picked: isPicked(row) }">
        <div class="rec-head">
          <el-checkbox :model-value="isPicked(row)" @change="val => toggle(val, row)" />
          <span class="rec-name">{{ row.full_name }}</span>
          <el-tag v-if="row.table_name_cn" size="small" effect="plain">{{ row.table_name_cn }}</el-tag>
          <el-tag v-if="row.source_code" size="small" type="info" effect="plain">{{ row.source_code }}</el-tag>
          <span class="rec-score">{{ row.score }} 分</span>
        </div>
        <el-collapse-transition>
          <div class="rec-reasons">
            <el-tag v-for="reason in row.match_reasons" :key="reason" size="small" type="info" effect="plain">{{ reason }}</el-tag>
          </div>
        </el-collapse-transition>
      </div>
    </template>
    <el-empty v-else-if="!loading" description="无推荐结果：补充问题关键词或手动选表" :image-size="60" />
  </div>
</template>

<script setup lang="ts">
import type { AiSqlRecommendTable } from "@/api/asset";

const props = defineProps<{
  tables: AiSqlRecommendTable[];
  pickedKeys: string[];
  loading?: boolean;
}>();
const emit = defineEmits<{ (e: "toggle", row: AiSqlRecommendTable): void; (e: "refresh"): void }>();

function isPicked(row: AiSqlRecommendTable) {
  return props.pickedKeys.includes(row.full_name);
}
function toggle(_val: unknown, row?: AiSqlRecommendTable) {
  if (row) emit("toggle", row);
}
</script>

<style scoped>
.recommend-panel { display: flex; flex-direction: column; gap: 8px; }
.panel-toolbar { display: flex; align-items: center; justify-content: space-between; }
.hint { color: var(--el-text-color-secondary); font-size: 12px; }
.rec-card { padding: 8px 10px; border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.rec-card.picked { border-color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.rec-head { display: flex; align-items: center; gap: 8px; }
.rec-name { font-family: monospace; }
.rec-score { margin-left: auto; color: var(--el-text-color-secondary); font-size: 12px; }
.rec-reasons { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
</style>

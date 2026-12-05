<template>
  <div class="bucket-bar" data-testid="risk-bucket-bar">
    <div
      v-for="b in bars"
      :key="b.key"
      class="bucket"
      :class="[`bucket-${b.key}`, { active: active === b.key }]"
      :data-testid="`bucket-${b.key}`"
      @click="$emit('select', active === b.key ? '' : b.key)"
    >
      <span class="num">{{ stats?.buckets?.[b.key] ?? 0 }}</span>
      <span class="lbl">{{ b.label }}</span>
    </div>
    <span class="hint">优先级 risk&gt;caution&gt;safe，点击过滤（分页前执行）</span>
  </div>
</template>

<script setup lang="ts">
import type { RelationRiskBucket, RelationRiskStats } from "@/api/asset";

defineOptions({ name: "RelationRiskBucketBar" });

defineProps<{
  stats: RelationRiskStats | null;
  active: RelationRiskBucket | "";
}>();

defineEmits<{ (e: "select", b: RelationRiskBucket | ""): void }>();

const bars: { key: RelationRiskBucket; label: string }[] = [
  { key: "risk", label: "风险（禁批）" },
  { key: "caution", label: "谨慎（需知悉）" },
  { key: "safe", label: "安全" }
];
</script>

<style scoped>
.bucket-bar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 8px;
}
.bucket {
  min-width: 110px;
  padding: 8px 12px;
  border-radius: 6px;
  border: 1px solid var(--el-border-color);
  cursor: pointer;
  text-align: center;
}
.bucket .num {
  font-size: 20px;
  font-weight: 600;
  display: block;
}
.bucket .lbl {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.bucket-risk .num {
  color: var(--el-color-danger);
}
.bucket-caution .num {
  color: var(--el-color-warning);
}
.bucket-safe .num {
  color: var(--el-color-success);
}
.bucket.active {
  border-color: var(--el-color-primary);
}
.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>

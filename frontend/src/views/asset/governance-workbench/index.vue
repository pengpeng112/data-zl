<template>
  <div class="governance-workbench-page">
    <RePageHeader
      title="治理快审工作台"
      subtitle="分类候选转正、值域字段聚类确认、关系风险分桶三类人工快审（PKG-DAY4-PRO）。"
    >
      <template #actions>
        <el-tag size="small" type="info">职责分离：提案人≠审批人</el-tag>
      </template>
    </RePageHeader>
    <el-card shadow="never" class="main-card">
      <el-tabs v-model="activeTab">
        <el-tab-pane
          v-if="tabVisible.classification"
          label="分类快审"
          name="classification"
          lazy
          data-testid="wb-tab-classification"
        >
          <ClassificationSmartWorkbench :initial-status="initialStatus" />
        </el-tab-pane>
        <el-tab-pane
          v-if="tabVisible.valueDomain"
          label="值域字段聚类"
          name="valueDomain"
          lazy
          data-testid="wb-tab-valueDomain"
        >
          <ValueDomainColumnCluster :initial-conflicted-only="initialConflictedOnly" />
        </el-tab-pane>
        <el-tab-pane
          v-if="tabVisible.relation"
          label="关系风险分桶"
          name="relation"
          lazy
          data-testid="wb-tab-relation"
        >
          <RelationRiskWorkbench :initial-bucket="initialBucket" />
        </el-tab-pane>
      </el-tabs>
      <el-alert
        v-if="noTabPermitted"
        type="warning"
        :closable="false"
        show-icon
        title="当前账号无任何快审权限（需 ds.read / value_domain.read / asset.relation.review 之一）"
        data-testid="wb-no-perm"
      />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { storageLocal } from "@pureadmin/utils";
import { hasUserPermission } from "@/utils/permission";
import RePageHeader from "@/components/RePageHeader/index.vue";
import ClassificationSmartWorkbench from "./ClassificationSmartWorkbench.vue";
import ValueDomainColumnCluster from "./ValueDomainColumnCluster.vue";
import RelationRiskWorkbench from "./RelationRiskWorkbench.vue";

defineOptions({ name: "AssetGovernanceWorkbench" });

const route = useRoute();

type TabName = "classification" | "valueDomain" | "relation";
const VALID_TABS: readonly TabName[] = ["classification", "valueDomain", "relation"];
const VALID_STATUS = ["pending_approval", "active", "confirmed"] as const;
const VALID_BUCKET = ["safe", "caution", "risk"] as const;

/** 各 Tab 进入权限（与路由 meta.auths 同源；无权 Tab 不渲染不挂载） */
const TAB_AUTH: Record<TabName, string[]> = {
  classification: ["ds.read"],
  valueDomain: ["value_domain.read"],
  relation: ["asset.relation.review"]
};

// 与 @/utils/auth 的 userKey 同值；此处不直接导入以避免测试环境拉起完整路由表
const USER_KEY = "user-info";

function currentUserProfile(): { permissions?: string[]; roles?: string[] } | null {
  try {
    return storageLocal().getItem<{ permissions?: string[]; roles?: string[] }>(USER_KEY) ?? null;
  } catch {
    return null;
  }
}

/** PKG-FIX-1：Tab 按权展示 + lazy 懒挂载——无权子组件不挂载，不自动乱发 403 请求 */
const tabVisible = computed<Record<TabName, boolean>>(() => {
  const profile = currentUserProfile();
  return {
    classification: TAB_AUTH.classification.some(c => hasUserPermission(c, profile)),
    valueDomain: TAB_AUTH.valueDomain.some(c => hasUserPermission(c, profile)),
    relation: TAB_AUTH.relation.some(c => hasUserPermission(c, profile))
  };
});
const noTabPermitted = computed(() => !VALID_TABS.some(t => tabVisible.value[t]));

/** 默认激活当前用户有权访问的第一个 Tab（防止 activeTab 指向无权 Tab） */
function firstPermittedTab(): TabName {
  return VALID_TABS.find(t => tabVisible.value[t]) ?? "classification";
}

function parseDirectQuery(q: Record<string, unknown>) {
  const tab =
    typeof q.tab === "string" && (VALID_TABS as readonly string[]).includes(q.tab)
      ? (q.tab as TabName)
      : null;
  return {
    tab,
    status:
      typeof q.status === "string" && (VALID_STATUS as readonly string[]).includes(q.status)
        ? q.status
        : "",
    conflictedOnly: q.conflicted === true || q.conflicted === "true",
    bucket:
      typeof q.bucket === "string" && (VALID_BUCKET as readonly string[]).includes(q.bucket)
        ? q.bucket
        : ""
  };
}

/**
 * PKG-FIX-1（P1-03 竞态根治第一层）：setup 时同步解析初始 route.query，
 * 再初始化 initialStatus / initialConflictedOnly / initialBucket / activeTab——
 * 子组件首挂载即拿到正确筛选 prop，不再"先空 prop 全量请求、后补筛选请求"。
 *
 * 竞态根因备注（Day5 遗留项的最终定位）：lay-content 以 :key="fullPath" 挂载
 * 页面组件——任何 router.replace 清参都会改变 fullPath 使整页重挂载，新实例以
 * 空筛选再次全量请求并覆盖首屏结果。故本页【不做 URL 清参】：刷新重复套用同一
 * 筛选幂等无害；参数变化本身即产生新 keyed 实例并在此同步消费。
 */
const initialQuery = parseDirectQuery((route.query ?? {}) as Record<string, unknown>);
const activeTab = ref<TabName>(
  initialQuery.tab && tabVisible.value[initialQuery.tab]
    ? initialQuery.tab
    : firstPermittedTab()
);
const initialStatus = ref(initialQuery.status);
const initialConflictedOnly = ref(initialQuery.conflictedOnly);
const initialBucket = ref(initialQuery.bucket);

/**
 * 215 Day5 治理待办直达（welcome 脉冲区 → 本页）：消费 ?tab=&status=&conflicted=&bucket=，
 * 全部白名单校验；非法值忽略。
 * PKG-FIX-1：首轮 query 已在 setup 同步消费；此 watch 只兜底"同实例晚到 query"
 * （keep-alive 命中缓存 fullPath 未变而 query 变化等边缘时序）。绝不 replace 清参
 * （会触发 keyed 整页重挂载 → 竞态复发，见上方备注）。
 */
let lastConsumedQuery = JSON.stringify((route.query ?? {}) as Record<string, unknown>);
watch(
  () => route.fullPath,
  () => {
    const q = route.query as Record<string, unknown>;
    const signature = JSON.stringify(q);
    if (signature === lastConsumedQuery) return;
    lastConsumedQuery = signature;

    const parsed = parseDirectQuery(q);
    if (parsed.tab && tabVisible.value[parsed.tab]) activeTab.value = parsed.tab;
    if (parsed.status) initialStatus.value = parsed.status;
    if (parsed.conflictedOnly) initialConflictedOnly.value = true;
    if (parsed.bucket) initialBucket.value = parsed.bucket;
  }
);
</script>

<style scoped>
.governance-workbench-page .main-card {
  margin-top: 12px;
}
</style>

<script setup lang="ts">
/**
 * 215 Day5 D5-S2：AI 治理脉搏区（welcome 首页）。
 *
 * 数据来自父组件一次 summary 请求的 ai_governance_pulse 段——本组件不发任何请求。
 * 四入口：AI SQL / Copilot / AI 质控 / 图谱（真实调用徽标 + 权限控制：无权限不渲染
 * 可点击入口）。治理待办直达复用 Day4 §10 筛选参数；目标工作台消费并校验参数。
 *
 * 状态契约（与后端口径一致）：
 * - available=false 的子块显示"不可用 + 简短状态"，绝不显示 0 冒充"没有待办"；
 * - 真实空库（available=true 且计数 0）显示 0 / 暂无数据；
 * - 0 分母不显示百分比，显示"暂无数据"；候选不计入已完成。
 * - 原四态（加载中/失败/空/正常）由父组件保持；本区自身有 可用/不可用 状态。
 */
import { computed } from "vue";
import { useRouter } from "vue-router";
import {
  hasUserPermission
} from "@/utils/permission";
import { storageLocal } from "@pureadmin/utils";

// 与 @/utils/auth 的 userKey 同值；此处不直接导入以避免测试环境拉起完整路由表
const USER_KEY = "user-info";

interface PulsePermissionProfile {
  permissions?: Array<string>;
  roles?: Array<string>;
}
import type {
  AiGovernancePulse,
  AiGovernanceProgress
} from "@/api/asset";

defineOptions({ name: "AiGovernancePulseSection" });

const props = defineProps<{
  pulse: AiGovernancePulse | null;
}>();

const router = useRouter();

function currentUserProfile(): PulsePermissionProfile | null {
  try {
    return storageLocal().getItem<PulsePermissionProfile>(USER_KEY) ?? null;
  } catch {
    return null;
  }
}

/**
 * PKG-FIX-1：auth 数组为"任一满足即放行"（OR）——分类待办对审批/管理/查看
 * 三类角色都应可见；单码入口行为不变。角色通配（platform_admin 等）由
 * hasUserPermission 内部处理。
 */
function can(codes: string[]): boolean {
  return codes.some(code => hasUserPermission(code, currentUserProfile()));
}

function section(name: string) {
  return props.pulse?.sections.find(s => s.section === name) || null;
}

const aiSql = computed(() => section("ai_sql"));
const askAsset = computed(() => section("ask_asset"));
const aiQuality = computed(() => section("ai_quality"));
const progress = computed(() => {
  const s = section("governance_progress");
  return s && s.available ? (s as unknown as AiGovernanceProgress & { section: string }) : null;
});
const issues = computed(() => section("quality_issues"));

/** 分母>0 才显示百分比；0 分母返回 null（前端显示"暂无数据"） */
function ratio(done: number | undefined, total: number | undefined): number | null {
  if (!total || total <= 0) return null;
  return Math.min(100, Math.round(((done || 0) / total) * 100));
}

interface Entry {
  key: string;
  label: string;
  count: number | null;
  unit: string;
  hint: string;
  available: boolean;
  href: string;
  auth: string[];
  icon: string;
}

const entries = computed<Entry[]>(() => {
  const sql = aiSql.value;
  const ask = askAsset.value;
  const q = aiQuality.value;
  const rel = progress.value?.relations;
  return [
    {
      key: "ai_sql",
      label: "AI SQL 生成",
      count: sql?.available ? Number(sql.generated_total ?? 0) : null,
      unit: "次成功",
      hint: sql?.available ? `近 7 天 ${Number(sql.last_7d ?? 0)} 次` : String(sql?.error || "不可用"),
      available: !!sql?.available,
      href: "/asset/ai-sql",
      auth: ["ai.context.read"],
      icon: "ri:terminal-box-line"
    },
    {
      key: "copilot",
      label: "资产问答 Copilot",
      count: ask?.available ? Number(ask.total ?? 0) : null,
      unit: "次问答",
      hint: ask?.available ? `近 7 天 ${Number(ask.last_7d ?? 0)} 次` : String(ask?.error || "不可用"),
      available: !!ask?.available,
      href: "/asset/ai-sql?mode=copilot",
      auth: ["ai.context.read"],
      icon: "ri:chat-smart-2-line"
    },
    {
      key: "ai_quality",
      label: "AI 质控任务",
      count: q?.available ? Number(q.jobs_total ?? 0) : null,
      unit: "个任务",
      hint: q?.available ? `已出结果 ${Number(q.results_total ?? 0)} 项` : String(q?.error || "不可用"),
      available: !!q?.available,
      href: "/asset/ai-quality",
      auth: ["asset.quality.ai.view"],
      icon: "ri:microscope-line"
    },
    {
      key: "graph",
      label: "正式关系图谱",
      count: rel ? Number(rel.formal ?? 0) : null,
      unit: "条 formal",
      hint: rel
        ? `候选 ${Number(rel.candidate ?? 0)} · 复核工单 ${Number(rel.pending_reviews ?? 0)}`
        : "不可用",
      available: !!rel,
      href: "/asset/graph",
      auth: ["asset.graph.view"],
      icon: "ri:share-line"
    }
  ];
});

const todos = computed(() => {
  const cls = progress.value?.classifications;
  const vd = progress.value?.value_domains;
  const rel = progress.value?.relations;
  return [
    {
      key: "cls_pending",
      label: "分类待审",
      count: cls && cls.pending_approval !== undefined ? Number(cls.pending_approval) : null,
      available: !!cls,
      href: "/asset/governance-workbench?tab=classification&status=pending_approval",
      auth: ["ds.classification.review", "ds.classification.manage", "ds.read"],
      note: cls ? `分母：当前有效对象 ${Number(cls.current_effective_objects ?? 0)}` : "不可用"
    },
    {
      key: "vd_conflicted",
      label: "值域冲突待裁决",
      count: vd && vd.conflicted !== undefined ? Number(vd.conflicted) : null,
      available: !!vd,
      href: "/asset/governance-workbench?tab=valueDomain&conflicted=true",
      auth: ["value_domain.read", "value_domain.confirm"],
      note: vd ? `conflicted 为交叉维度（码行总数 ${Number(vd.total ?? 0)}）` : "不可用"
    },
    {
      key: "rel_reviews",
      label: "关系复核待办",
      count: rel && rel.pending_reviews !== undefined ? Number(rel.pending_reviews) : null,
      available: !!rel,
      href: "/asset/governance-workbench?tab=relation&bucket=caution",
      auth: ["asset.relation.review"],
      note: rel ? `review 工单与资产表不重复加总` : "不可用"
    }
  ];
});

const issuesOpen = computed(() =>
  issues.value?.available ? Number(issues.value.open ?? 0) : null
);

function go(href: string) {
  router.push(href);
}
</script>

<template>
  <section
    class="pulse-section"
    :class="{ 'is-degraded': pulse?.degraded }"
    data-testid="ai-governance-pulse"
  >
    <header class="pulse-header">
      <div>
        <h2>AI 治理脉搏</h2>
        <p>真实调用计数与治理进度（复用总览聚合，一次请求）</p>
      </div>
      <span
        v-if="pulse?.degraded"
        class="pulse-degraded"
        title="部分子指标暂不可用；已有指标不受影响"
      >
        部分不可用 {{ pulse.available_sections }}/{{ pulse.total_sections }}
      </span>
    </header>

    <div class="pulse-grid">
      <template v-for="e in entries" :key="e.key">
        <article
          v-if="can(e.auth)"
          class="pulse-card"
          :class="{ clickable: e.available }"
          :data-testid="`pulse-entry-${e.key}`"
          @click="e.available && go(e.href)"
        >
          <div class="pulse-card-head">
            <span class="pulse-label">{{ e.label }}</span>
            <span class="pulse-live" :class="{ off: !e.available }">
              {{ e.available ? "真实调用" : "不可用" }}
            </span>
          </div>
          <div class="pulse-value">
            <template v-if="e.available">
              <strong>{{ e.count === null ? "—" : e.count }}</strong>
              <em>{{ e.unit }}</em>
            </template>
            <template v-else>
              <strong class="pulse-na">不可用</strong>
              <em>{{ e.hint }}</em>
            </template>
          </div>
          <p class="pulse-hint">{{ e.hint }}</p>
        </article>
      </template>
    </div>

    <div class="pulse-progress" data-testid="pulse-governance-progress">
      <template v-for="t in todos" :key="t.key">
        <div
          v-if="can(t.auth)"
          class="todo-row"
          :class="{ clickable: t.available }"
          :data-testid="`pulse-todo-${t.key}`"
          @click="t.available && go(t.href)"
        >
          <span class="todo-label">{{ t.label }}</span>
          <template v-if="t.available">
            <span class="todo-count" :class="{ zero: !t.count }">
              {{ t.count === null ? "—" : t.count }}
            </span>
            <span class="todo-note">{{ t.note }}</span>
          </template>
          <template v-else>
            <span class="todo-count na">不可用</span>
          </template>
        </div>
      </template>
      <div
        v-if="can(['quality.issue.read', 'quality.issue.read_all'])"
        class="todo-row"
        :class="{ clickable: issuesOpen !== null }"
        data-testid="pulse-todo-issues"
        @click="issuesOpen !== null && go('/quality/issues')"
      >
        <span class="todo-label">质量问题待办</span>
        <template v-if="issuesOpen !== null">
          <span class="todo-count" :class="{ zero: !issuesOpen }">{{ issuesOpen }}</span>
          <span class="todo-note">open=非终止态；resolved 单列，不与 open 加总</span>
        </template>
        <template v-else>
          <span class="todo-count na">不可用</span>
        </template>
      </div>
    </div>
  </section>
</template>

<style scoped lang="scss">
.pulse-section {
  margin-bottom: 16px;
  padding: 16px;
  background: rgb(15 23 42 / 48%);
  border: 1px solid rgb(148 163 184 / 12%);
  border-radius: var(--radius-lg);
}

.pulse-header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;

  h2 {
    margin: 0;
    font-size: 16px;
    font-weight: 800;
    color: var(--dark-text-primary);
  }

  p {
    margin: 4px 0 0;
    font-size: 12px;
    color: var(--dark-text-secondary);
  }
}

.pulse-degraded {
  padding: 2px 10px;
  font-size: 12px;
  color: #fbbf24;
  border: 1px solid rgb(251 191 36 / 45%);
  border-radius: 999px;
}

.pulse-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.pulse-card {
  padding: 12px;
  border: 1px solid rgb(148 163 184 / 14%);
  border-radius: var(--radius-base);

  &.clickable {
    cursor: pointer;

    &:hover {
      border-color: rgb(14 165 233 / 35%);
    }
  }
}

.pulse-card-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}

.pulse-label {
  font-size: 13px;
  font-weight: 700;
  color: var(--dark-text-regular);
}

.pulse-live {
  padding: 1px 8px;
  font-size: 11px;
  color: #34d399;
  border: 1px solid rgb(52 211 153 / 40%);
  border-radius: 999px;

  &.off {
    color: #fb7185;
    border-color: rgb(251 113 133 / 40%);
  }
}

.pulse-value {
  margin-top: 8px;

  strong {
    font-size: 22px;
    font-weight: 850;
    color: #fff;
  }

  em {
    margin-left: 4px;
    font-size: 12px;
    font-style: normal;
    color: var(--dark-text-secondary);
  }

  .pulse-na {
    font-size: 15px;
    color: #fb7185;
  }
}

.pulse-hint {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--dark-text-secondary);
}

.pulse-progress {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed rgb(148 163 184 / 16%);
}

.todo-row {
  display: flex;
  gap: 10px;
  align-items: center;
  font-size: 13px;

  &.clickable {
    cursor: pointer;

    &:hover .todo-label {
      color: var(--accent-400);
    }
  }
}

.todo-label {
  min-width: 120px;
  font-weight: 700;
  color: var(--dark-text-regular);
}

.todo-count {
  min-width: 40px;
  font-weight: 850;
  color: #fbbf24;

  &.zero {
    color: var(--dark-text-secondary);
  }

  &.na {
    color: #fb7185;
  }
}

.todo-note {
  font-size: 12px;
  color: var(--dark-text-secondary);
}

@media (max-width: 1080px) {
  .pulse-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .pulse-grid {
    grid-template-columns: 1fr;
  }
}
</style>

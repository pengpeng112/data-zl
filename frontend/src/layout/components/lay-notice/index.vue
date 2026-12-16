<script setup lang="ts">
import { ref, computed, onMounted, watch } from "vue";
import { useRoute } from "vue-router";
import type { DropdownInstance } from "element-plus";
import { buildNoticesTabs, noticesData } from "./data";
import NoticeList from "./components/NoticeList.vue";
import { listQualityNotifications } from "@/api/quality";
import { hasUserPermission } from "@/utils/permission";
import { storageLocal } from "@pureadmin/utils";
import BellIcon from "~icons/ep/bell";

// 与 @/utils/auth 的 userKey 同值；此处不直接导入以避免测试环境拉起完整路由表
const USER_KEY = "user-info";

// 215 E7：铃铛接线后端站内待办；未读数为徽标值，失败/无权限保持空态不阻塞顶栏
const noticesNum = ref(0);
const notices = ref(noticesData);
const activeKey = ref(noticesData[0]?.key);
const dropdownRef = ref<DropdownInstance>();
const route = useRoute();

// DEF-225-T2-01（227 阶段A）：无 quality.notification.read 权限的账号不再
// 发起通知请求，消除顶栏每页 1 条 403 控制台噪音（保持空态、不阻塞顶栏）。
function canReadQualityNotifications(): boolean {
  try {
    const profile = storageLocal().getItem<{
      permissions?: string[];
      roles?: string[];
    }>(USER_KEY) ?? null;
    return hasUserPermission("quality.notification.read", profile);
  } catch {
    return false;
  }
}

async function loadNotices() {
  if (!canReadQualityNotifications()) return;
  try {
    const resp = await listQualityNotifications({ page_size: 50 });
    notices.value = buildNoticesTabs(resp.items ?? []);
    noticesNum.value = resp.unread ?? 0;
  } catch {
    // 后端不可达：保持空态默认页签
  }
}

onMounted(loadNotices);

// F07：路由切换时关闭仍打开的通知弹层，避免遮挡新页面；
// 仅监听 fullPath 变化，通知数据刷新不触发本回调，不会误关刚打开的弹层。
watch(
  () => route.fullPath,
  () => {
    dropdownRef.value?.handleClose?.();
  }
);

const getLabel = computed(
  () => item =>
    item.name + (item.list.length > 0 ? `(${item.list.length})` : "")
);
</script>

<template>
  <el-dropdown
    ref="dropdownRef"
    trigger="click"
    placement="bottom-end"
  >
    <!-- F06：改为原生 button，保留原 class/视觉，补可读名称与键盘能力 -->
    <button
      type="button"
      :class="[
        'dropdown-badge',
        'navbar-bg-hover',
        'select-none',
        Number(noticesNum) !== 0 && 'mr-[10px]'
      ]"
      aria-label="通知中心"
      title="通知中心"
    >
      <el-badge :value="Number(noticesNum) === 0 ? '' : noticesNum" :max="99">
        <span class="header-notice-icon">
          <IconifyIconOffline :icon="BellIcon" />
        </span>
      </el-badge>
    </button>
    <template #dropdown>
      <el-dropdown-menu>
        <el-tabs
          v-model="activeKey"
          :stretch="true"
          class="dropdown-tabs"
          :style="{ width: notices.length === 0 ? '200px' : '330px' }"
        >
          <el-empty
            v-if="notices.length === 0"
            description="暂无消息"
            :image-size="60"
          />
          <span v-else>
            <template v-for="item in notices" :key="item.key">
              <el-tab-pane :label="getLabel(item)" :name="`${item.key}`">
                <el-scrollbar max-height="330px">
                  <div class="noticeList-container">
                    <NoticeList :list="item.list" :emptyText="item.emptyText" />
                  </div>
                </el-scrollbar>
              </el-tab-pane>
            </template>
          </span>
        </el-tabs>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>

<style lang="scss" scoped>
button.dropdown-badge {
  padding: 0;
  border: none;
  background: transparent;
  color: inherit;
  font: inherit;
}

.dropdown-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 48px;
  cursor: pointer;

  .header-notice-icon {
    font-size: 18px;
  }
}

.dropdown-tabs {
  .noticeList-container {
    padding: 15px 24px 0;
  }

  :deep(.el-tabs__header) {
    margin: 0;
  }

  :deep(.el-tabs__nav-wrap)::after {
    height: 1px;
  }

  :deep(.el-tabs__nav-wrap) {
    padding: 0 36px;
  }
}
</style>

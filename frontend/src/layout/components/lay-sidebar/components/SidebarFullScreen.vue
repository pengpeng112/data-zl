<script setup lang="ts">
import { ref, watch } from "vue";
import { useNav } from "@/layout/hooks/useNav";

const screenIcon = ref();
const { toggle, isFullscreen, Fullscreen, ExitFullscreen } = useNav();

isFullscreen.value = !!(
  document.fullscreenElement ||
  document.webkitFullscreenElement ||
  document.mozFullScreenElement ||
  document.msFullscreenElement
);

watch(
  isFullscreen,
  full => {
    screenIcon.value = full ? ExitFullscreen : Fullscreen;
  },
  {
    immediate: true
  }
);
</script>

<template>
  <!-- F06：改为原生 button，按状态提供可读名称，保留原 class/视觉 -->
  <button
    type="button"
    class="fullscreen-icon navbar-bg-hover"
    :aria-label="isFullscreen ? '退出全屏' : '进入全屏'"
    :title="isFullscreen ? '退出全屏' : '进入全屏'"
    @click="toggle"
  >
    <IconifyIconOffline :icon="screenIcon" />
  </button>
</template>

<style scoped>
button.fullscreen-icon {
  padding: 0;
  border: none;
  background: transparent;
  color: inherit;
  font: inherit;
}
</style>

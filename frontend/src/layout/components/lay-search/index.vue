<script setup lang="ts">
import { useBoolean } from "../../hooks/useBoolean";
import SearchModal from "./components/SearchModal.vue";

const { bool: show, toggle } = useBoolean();
function handleSearch() {
  toggle();
}
</script>

<template>
  <div>
    <!-- F06：改为原生 button，保留原 class/视觉，补可读名称与键盘能力 -->
    <button
      type="button"
      class="search-container w-[40px] h-[48px] flex-c cursor-pointer navbar-bg-hover"
      aria-label="搜索菜单"
      title="搜索菜单"
      @click="handleSearch"
    >
      <IconifyIconOffline icon="ri/search-line" />
    </button>
    <SearchModal v-model:value="show" />
  </div>
</template>

<style scoped>
button.search-container {
  padding: 0;
  border: none;
  background: transparent;
  color: inherit;
  font: inherit;
}
</style>

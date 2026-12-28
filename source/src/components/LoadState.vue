<script setup lang="ts">
import Icon from "./Icon.vue";
import { ElSkeleton } from "element-plus";
defineProps<{ error: string }>();
defineEmits<{ retry: [] }>();
</script>
<template>
  <div v-if="error" class="load-error" role="alert">
    <Icon name="warning" :size="20" /><span>{{ error }}</span>
    <el-button @click="$emit('retry')">重新加载</el-button>
  </div>
  <ElSkeleton v-else :rows="4" animated role="status" aria-label="正在加载" />
</template>
<style scoped>
.load-error { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 14px; color: var(--ink); overflow-wrap: anywhere; padding: 36px 0; }
.load-error svg { color: var(--coral); }
.el-skeleton {
  padding: 28px 0;
  --el-skeleton-color: #f0f4fb;
  --el-skeleton-to-color: #f9fbff;
}
</style>

<script setup lang="ts">
import { ElMessage } from "element-plus";
import Icon from "./Icon.vue";

const props = defineProps<{ label: string; code: string; copyLabel?: string }>();

async function copy() {
  try {
    await navigator.clipboard.writeText(props.code);
    ElMessage.success("已复制");
  } catch {
    ElMessage.warning("当前浏览器无法使用剪贴板，请选中文字复制");
  }
}
</script>

<template>
  <div class="example">
    <div class="code-block-header">
      <span>{{ label }}</span>
      <button class="icon-btn" :aria-label="copyLabel || '复制' + label" @click="copy">
        <Icon name="copy" :size="16" />
      </button>
    </div>
    <pre class="api-code"><code>{{ code }}</code></pre>
  </div>
</template>

<style scoped>
.example { margin: 14px 0; overflow-wrap: anywhere; }
.code-block-header { color: #c0dbff; background: #233858; border: 0; padding: 6px 14px; border-radius: 12px 12px 0 0; font-family: var(--mono); }
.code-block-header button { color: white; }
.code-block-header button:hover { background: #ffffff1f; }
.api-code { color: #cdeafe; border-radius: 0 0 12px 12px; white-space: pre-wrap; padding-block: 14px; }
code { font-family: var(--mono); }
</style>

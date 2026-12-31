<script setup lang="ts">
import ChatMarkdown from "./ChatMarkdown.vue";
import LoadState from "./LoadState.vue";
import { useTimedResource } from "../services/discussions";

const props = defineProps<{ problem: string; version: string; exam?: string }>();
const query = new URLSearchParams({ version: props.version });
if (props.exam) query.set("exam", props.exam);
const { data, error, load } = useTimedResource<{ content: string; serverTime: string; nextChange: string | null }>(
  "/problems/" + encodeURIComponent(props.problem) + "/solution?" + query,
);
</script>

<template>
  <article class="solution" aria-label="参考题解">
    <ChatMarkdown v-if="data" :content="data.content" interactive-code />
    <LoadState v-else :error="error" @retry="load" />
  </article>
</template>

<style scoped>
.solution { min-width: 0; line-height: 1.85; overflow-wrap: anywhere; color: var(--secondary); }
.solution :deep(h2) { display: flex; align-items: center; gap: 8px; color: var(--ink); font-size: 16px; margin: 22px 0 9px; }
.solution :deep(h2:first-child) { margin-top: 0; }
.solution :deep(pre.api-code) { white-space: pre; overflow-x: auto; }
.solution :deep(h2)::before { content: ""; width: 4px; height: 15px; border-radius: 2px; background: var(--blue); }
</style>

<script setup lang="ts">
import type { AssessmentReport } from "../services/contracts";
defineProps<{ dimension: AssessmentReport["dimensions"][number] }>();
</script>

<template>
  <details v-for="rule in dimension.criteria" :key="rule.id">
    <summary>{{ rule.name }} <span>占本项 {{ rule.weight }}%</span> <b>{{ rule.score }} 分</b></summary>
    <template v-for="entry in dimension.evidence.filter(e => e.criterion === rule.id)" :key="entry.criterion">
      <p>{{ entry.description }}</p>
      <code v-if="entry.quote">{{ entry.file ?? '验证说明' }}:{{ entry.line }}　{{ entry.quote }}</code>
    </template>
  </details>
  <div v-for="(entry, index) in dimension.evidence.filter(e => !e.criterion || !dimension.criteria)" :key="index">
    <p>{{ entry.description }}</p>
    <code v-if="entry.file || entry.source">{{ entry.file ?? '验证说明' }}:{{ entry.line }}　{{ entry.quote }}</code>
  </div>
  <p v-if="dimension.suggestion"><b>改进建议</b> {{ dimension.suggestion }}</p>
</template>

<style scoped>
summary { cursor: pointer; color: #2454a6; font-size: 14px; padding: 8px 0; line-height: 1.6; }
summary span { color: var(--secondary); font-size: 12px; }
summary b { white-space: nowrap; margin-left: 4px; }
details { border-bottom: 1px solid var(--line); }
details[open] { padding-bottom: 10px; }
code { display: block; padding: 10px 12px; background: #f2f6fb; border-radius: 8px; color: #294067; line-height: 1.65; }
details, p { margin: 6px 0; }
details, code, p { overflow-wrap: anywhere; white-space: pre-wrap; }
</style>

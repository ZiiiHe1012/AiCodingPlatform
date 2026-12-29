<script setup lang="ts">
import type { AgentActivityRecord } from "./AgentActivity.vue";

defineProps<{ activity?: AgentActivityRecord }>();
</script>

<template>
  <svg class="assistant-mark" viewBox="0 0 64 64" fill="none" aria-hidden="true"
    :data-state="activity?.status ?? 'idle'"
    :data-step="activity?.status === 'running' ? activity.steps.at(-1)?.kind : undefined">
    <g class="orbit">
      <ellipse cx="32" cy="62" rx="28" ry="3" fill="#e4eeff" />
      <path d="M-25 28h20l12-8h12m59 26H60l-9 6H31" stroke="#a2bcfb" />
      <ellipse cx="32" cy="31" rx="57" ry="14" transform="rotate(-15 32 31)" stroke="#9ab9ff" stroke-dasharray="3 4" />
      <circle cx="-12" cy="49" r="3" fill="#70a4ff" />
      <circle cx="80" cy="17" r="3" fill="var(--mint)" />
    </g>
    <g class="core" stroke-linejoin="round" stroke-linecap="round">
      <path d="M32 7 54 20v25L32 58 10 45V20Z" fill="currentColor" />
      <path d="M10 20 32 7l22 13-22 13Z" fill="white" opacity=".2" />
      <path d="M54 20v25L32 58V33Z" fill="#071e80" opacity=".2" />
      <path class="rim" d="M56 17 32 3 6 18v29l26 14 24-14" stroke="currentColor" stroke-width="3" />
      <path class="prompt" d="M22 23l10 9-10 9" stroke="white" stroke-width="4.5" />
      <path class="cursor" d="M36 41h10" stroke="#82ffe3" stroke-width="4.5" />
      <path class="scan" d="M14 32h36" stroke="#86ffe3" stroke-width="3" />
    </g>
  </svg>
</template>

<style scoped>
.assistant-mark {
  display: block;
  flex: none;
  width: 36px;
  color: var(--blue);
  overflow: visible;
}
.orbit, .scan { display: none; }
.assistant-art { width: 72px; max-width: 48%; margin: 0 auto 24px; }
.assistant-art .orbit { display: block; }
.core, .rim { transform-origin: center; }
[data-state="idle"] .core { animation: breathe 6s ease-in-out infinite; }
:is([data-state="pending"], [data-state="queued"], [data-state="running"]) .rim {
  animation: think 2s linear infinite;
}
:is([data-step="read"], [data-step="searched"], [data-step="edited"]) .rim { animation: none; }
:is([data-step="read"], [data-step="searched"]) .scan { display: block; animation: sweep 1.6s ease-in-out infinite; }
[data-step="edited"] .prompt { animation: assemble 1.6s ease-in-out infinite; }
[data-step="edited"] .cursor { animation: assemble 1.6s ease-in-out infinite reverse; }
[data-state="done"] .rim { stroke: var(--mint); animation: complete .6s var(--ease-out); }
[data-state="failed"] { color: #b73a4c; }
[data-state="cancelled"] { color: var(--muted); }
@keyframes breathe { 50% { scale: .94; opacity: .88; } }
@keyframes think { to { rotate: 1turn; } }
@keyframes sweep { 0%, 100% { translate: 0 -12px; opacity: 0; } 50% { opacity: 1; } 85% { translate: 0 12px; opacity: 0; } }
@keyframes assemble { 0%, 100% { opacity: .4; translate: -3px 0; } 45%, 65% { opacity: 1; translate: 0; } }
@keyframes complete { from { stroke-width: 8; opacity: .35; } }
</style>

<script setup lang="ts">
import { ElMessage } from "element-plus";
import { shallowRef, watch } from "vue";
import Icon from "./Icon.vue";

const props = defineProps<{ label: string; code: string; copyLabel?: string; language?: string }>();
const parts = shallowRef<{ text: string; kind: string }[]>([]);
watch(() => [props.code, props.language] as const, async ([code, name], _, cleanup) => {
  parts.value = [];
  if (!name) return;
  let stale = false;
  cleanup(() => { stale = true; });
  try {
    const { monaco } = await import("./languages");
    const lang = monaco.languages.getLanguages().find(l =>
      [l.id, ...(l.aliases || []), ...(l.extensions || []).map(e => e.slice(1))]
        .some(alias => alias.toLowerCase() === name.toLowerCase()));
    if (!lang) return;
    // Load the grammar, then render plain token text through Vue, never user-supplied HTML.
    await monaco.editor.colorize("", lang.id, {});
    if (stale) return;
    const lines = code.split("\n");
    parts.value = monaco.editor.tokenize(code, lang.id).flatMap((tokens, i) => [
      ...(i ? [{ kind: "", text: "\n" }] : []),
      ...tokens.map((token, j) => ({
        kind: token.type.split(".")[0],
        text: lines[i].slice(token.offset, tokens[j + 1]?.offset),
      })),
    ]);
  } catch { /* Plain code and copy remain available if the grammar cannot load. */ }
}, { immediate: true });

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
    <pre class="api-code"><code><template v-if="parts.length"><span v-for="(p, i) in parts" :key="i" :class="'token-' + p.kind">{{ p.text }}</span></template><template v-else>{{ code }}</template></code></pre>
  </div>
</template>

<style scoped>
.example { margin: 14px 0; overflow-wrap: anywhere; }
.code-block-header { color: #c0dbff; background: #233858; border: 0; padding: 6px 14px; border-radius: 12px 12px 0 0; font-family: var(--mono); }
.code-block-header button { color: white; }
.code-block-header button:hover { background: #ffffff1f; }
.api-code { color: #cdeafe; border-radius: 0 0 12px 12px; white-space: pre-wrap; padding-block: 14px; }
code { font-family: var(--mono); }
code .token-keyword { color: #d5adff; }
code .token-string { color: #7ee5c9; }
code .token-comment { color: #98acca; font-style: italic; }
code .token-number { color: #ffc789; }
code :is(.token-type, .token-tag, .token-attribute) { color: #83c6ff; }
</style>

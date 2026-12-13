<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from "vue";
import type { ProjectFiles } from "../types";
import type { WorkspaceInfo } from "../services/platform";

const props = defineProps<{ pid: string; info: WorkspaceInfo | null; files: ProjectFiles; version: number;
  frozen: boolean; test: string; running: boolean; output: string; upstream: boolean; practice: boolean }>();
const emit = defineEmits<{ run: [command: string]; fullCheck: [] }>();
const command = ref(""), preview = ref(""), error = ref(""), stale = ref(false), building = ref(false);
const viteUrl = ref("");
let controller: AbortController | undefined;

watch(() => props.files, () => { stale.value = true; }, { deep: true });
watch(() => props.frozen, locked => {
  if (locked) { controller?.abort(); preview.value = viteUrl.value = ""; }
});
onBeforeUnmount(() => controller?.abort());

async function render(vite = false) {
  if (props.frozen || building.value) return;
  controller?.abort();
  controller = new AbortController();
  viteUrl.value = "";
  const signal = controller.signal;
  building.value = true;
  error.value = "";
  stale.value = false;
  const files = { ...props.files };
  try {
    const engine = await import("../browser/javascript");
    if (vite) {
      const url = await engine.startVitePreview(files, signal);
      if (!signal.aborted) { preview.value = ""; viteUrl.value = url; }
    } else {
      const html = await engine.buildJavaScriptPreview(files, props.pid, signal);
      if (!signal.aborted) preview.value = html;
    }
  } catch (e) {
    if (!signal.aborted) error.value = (e as Error).message;
  } finally { building.value = false; }
}
</script>
<template>
  <div class="personal-sandbox">
    <p><strong>{{ info?.stack.toLowerCase().includes("python") ? "个人工作区" : "浏览器工作区" }}</strong><template v-if="info"> · {{ info.stack }} · <code>{{ info.id }}</code></template> · 草稿 v{{ version }}</p>
    <template v-if="upstream">
      <p>这道原仓题使用固定的Linux环境。点击完整验证，将当前代码送到教师端运行公开测试。</p>
      <el-button :loading="running" :disabled="frozen" @click="emit('fullCheck')">完整验证</el-button>
    </template>
    <form v-else @submit.prevent="emit('run', command.trim())">
      <label>终端命令<input v-model="command" :placeholder="test" maxlength="500" :disabled="frozen || running" /></label>
      <el-button native-type="submit" :loading="running" :disabled="frozen">执行命令</el-button>
    </form>
    <p v-if="practice && !upstream && info && !info.stack.toLowerCase().includes('python')" class="runtime-note">内置测试直接在浏览器执行。其他Node命令和Vite服务会联网加载StackBlitz工具链。</p>
    <pre v-if="output" class="terminal-output" tabindex="0" aria-label="终端输出">{{ output }}</pre>
    <template v-if="'index.html' in files">
      <div class="preview-actions"><strong>网页预览</strong>
        <span v-if="(preview || viteUrl) && stale" role="status">草稿已修改</span>
        <el-button :loading="building" :disabled="frozen" @click="render()">{{ preview ? "重新构建" : "构建网页预览" }}</el-button>
        <el-button v-if="practice" :disabled="frozen || building" @click="render(true)">启动Vite服务</el-button>
      </div>
      <p v-if="error" role="alert">{{ error }}</p>
      <iframe v-if="viteUrl && !frozen" title="Vite网页预览" credentialless sandbox="allow-scripts allow-same-origin" referrerpolicy="no-referrer" :src="viteUrl"></iframe>
      <iframe v-else-if="preview && !frozen" title="当前工程的网页预览" sandbox="allow-scripts" referrerpolicy="no-referrer" :srcdoc="preview"></iframe>
    </template>
  </div>
</template>
<style scoped>
.personal-sandbox {padding:.75rem 1rem; overflow:auto; max-height:68vh; font-size:13px}
.personal-sandbox p {margin:0 0 .75rem}
.personal-sandbox form,.preview-actions,.personal-sandbox label {display:flex; align-items:center; gap:.55rem; flex-wrap:wrap}
.personal-sandbox input {font:inherit; color:inherit; border:1px solid #cbd5e1; border-radius:5px; padding:.4rem .55rem}
.runtime-note {color:var(--muted); font-size:12px; padding-top:.5rem}
.terminal-output {white-space:pre-wrap; overflow-wrap:anywhere; max-height:13rem; overflow:auto; padding:.75rem 1rem; border-radius:8px; background:#f4f6fa; line-height:1.5}
.preview-actions {margin:1rem 0 .7rem; padding-top:.75rem; border-top:1px solid #e4e9f1}
.preview-actions .el-button {margin-left:auto}
.personal-sandbox iframe {box-sizing:border-box; width:100%; height:clamp(260px,43vh,560px); border:1px solid #d5dce6; border-radius:8px; background:white}
</style>

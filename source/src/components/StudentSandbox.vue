<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import type { ProjectFiles } from "../types";
import type { WorkspaceInfo } from "../services/platform";
import { useToolWindow } from "./toolWindow";

const props = defineProps<{
  pid: string; title: string; info: WorkspaceInfo | null; files: ProjectFiles; version: number;
  frozen: boolean; test: string; running: boolean; output: string; upstream: boolean; practice: boolean;
  execute: (command: string, signal: AbortSignal) => Promise<string | undefined>;
}>();
const input = ref<HTMLInputElement>(), log = ref<HTMLElement>();
const command = ref(""), running = ref(false), history = ref<string[]>([]), cursor = ref(0);
const transcript = ref<{ command: string; output?: string }[]>([]);
const preview = ref(""), viteUrl = ref(""), error = ref(""), stale = ref(false), building = ref(false);
let opened = false, savedInput = "", activeCommand: AbortController | undefined, build: AbortController | undefined;
const { target: terminal, open, close: closeTerminal } = useToolWindow("个人沙箱 · 命令终端", () => activeCommand?.abort());
const { target: previewWindow, open: openPreview, close: closePreview } = useToolWindow("网页预览", () => {
  build?.abort();
  preview.value = viteUrl.value = error.value = "";
  building.value = false;
});

function openTerminal() {
  if (!opened && props.output) {
    transcript.value.push({ command: props.upstream ? "完整验证" : props.test, output: props.output });
  }
  opened = true;
  open();
  void nextTick(() => input.value?.focus());
}
defineExpose({ openTerminal });

function recall(direction: number) {
  if (!history.value.length) return;
  if (cursor.value === history.value.length) savedInput = command.value;
  cursor.value = Math.min(history.value.length, Math.max(0, cursor.value + direction));
  command.value = history.value[cursor.value] ?? savedInput;
}

async function execute() {
  if (props.frozen || running.value || props.running) return;
  const text = props.upstream ? "完整验证" : command.value.trim() || props.test;
  history.value.push(text);
  if (history.value.length > 60) history.value.shift();
  cursor.value = history.value.length;
  command.value = savedInput = "";
  if (!props.upstream && /^(cls|clear)$/i.test(text)) {
    transcript.value = [];
    return;
  }
  activeCommand = new AbortController();
  running.value = true;
  transcript.value.push({ command: text });
  if (transcript.value.length > 60) transcript.value.shift();
  const entry = transcript.value[transcript.value.length - 1];
  try {
    entry.output = await props.execute(props.upstream ? "" : text, activeCommand.signal);
  } catch (e) { entry.output = (e as Error).message; }
  finally {
    activeCommand = undefined;
    running.value = false;
    await nextTick();
    if (log.value) log.value.scrollTop = log.value.scrollHeight;
    input.value?.focus();
  }
}

watch(() => props.files, () => { stale.value = true; }, { deep: true });
watch(() => props.frozen, locked => {
  if (locked) { activeCommand?.abort(); closePreview(); }
});

async function render(event: Event, vite = false) {
  if (props.frozen) return;
  const source = (event.currentTarget as HTMLElement).ownerDocument.defaultView ?? window;
  openPreview(source);
  if (building.value) return;
  build?.abort();
  const controller = build = new AbortController();
  preview.value = viteUrl.value = error.value = "";
  building.value = true;
  stale.value = false;
  const files = { ...props.files };
  try {
    const engine = await import("../browser/javascript");
    if (vite) {
      const url = await engine.startVitePreview(files, controller.signal);
      if (!controller.signal.aborted) viteUrl.value = url;
    } else {
      const html = await engine.buildJavaScriptPreview(files, props.pid, controller.signal);
      if (!controller.signal.aborted) preview.value = html;
    }
  } catch (e) {
    if (!controller.signal.aborted) error.value = (e as Error).message;
  } finally { if (build === controller) building.value = false; }
}
</script>
<template>
  <Teleport v-if="terminal" :to="terminal">
    <main class="exam-tool terminal" aria-label="个人沙箱">
      <header class="exam-tool-bar">
        <div><h1>命令终端</h1><p>{{ title }}<template v-if="info"> · {{ info.stack }}</template></p></div>
        <nav aria-label="终端操作">
          <template v-if="'index.html' in files">
            <button :disabled="frozen" @click="render($event)">构建网页预览</button>
            <button v-if="practice" :disabled="frozen" @click="render($event, true)">启动Vite服务</button>
          </template>
          <button @click="closeTerminal">返回编辑器</button>
        </nav>
      </header>
      <div ref="log" class="exam-terminal-log" tabindex="0" role="log" aria-label="终端输出">
        <p class="exam-terminal-meta"><strong>浏览器工作区</strong><template v-if="info"> · {{ info.id }}</template> · 草稿 v{{ version }}</p>
        <p v-if="upstream" class="exam-terminal-meta">点击完整验证后，教师端会在固定的Linux环境中运行公开测试。</p>
        <p v-else-if="practice && info && !info.stack.toLowerCase().includes('python')" class="exam-terminal-meta">其他Node命令和Vite服务会联网加载StackBlitz工具链。</p>
        <div v-for="(entry, i) in transcript" :key="i" class="exam-terminal-entry">
          <div><span class="exam-prompt">/project &gt;</span> {{ entry.command }}</div>
          <pre v-if="entry.output !== undefined">{{ entry.output }}</pre>
          <span v-else-if="running" role="status">运行中…</span>
        </div>
      </div>
      <form class="exam-terminal-input" @submit.prevent="execute">
        <template v-if="!upstream">
          <label :for="'command-' + pid" class="exam-prompt">/project &gt;</label>
          <input ref="input" :id="'command-' + pid" aria-label="终端命令" v-model="command" :placeholder="test"
            maxlength="500" autocomplete="off" spellcheck="false" :disabled="frozen || running || props.running"
            @keydown.up.prevent="recall(-1)" @keydown.down.prevent="recall(1)" />
        </template>
        <span v-if="frozen" role="status">当前工作区已只读</span>
        <button v-if="running" type="button" @click="activeCommand?.abort()">停止运行</button>
        <button v-else type="submit" :disabled="frozen || props.running">{{ upstream ? "完整验证" : "执行命令" }}</button>
      </form>
    </main>
  </Teleport>
  <Teleport v-if="previewWindow" :to="previewWindow">
    <main class="exam-tool preview" aria-label="网页预览">
      <header class="exam-tool-bar">
        <div><h1>网页预览</h1><p>{{ title }}<template v-if="stale"> · 草稿已修改</template></p></div>
        <nav aria-label="预览操作">
          <button :disabled="building || frozen" @click="render($event, !!viteUrl)">重新构建</button>
          <button @click="closePreview">关闭预览</button>
        </nav>
      </header>
      <p v-if="building" class="exam-preview-status" role="status">正在构建网页…</p>
      <p v-if="error" class="exam-preview-status" role="alert">{{ error }}</p>
      <iframe v-if="viteUrl && !frozen" title="Vite网页预览" credentialless sandbox="allow-scripts allow-same-origin"
        referrerpolicy="no-referrer" :src="viteUrl"></iframe>
      <iframe v-else-if="preview && !frozen" title="当前工程的网页预览" sandbox="allow-scripts" referrerpolicy="no-referrer" :srcdoc="preview"></iframe>
    </main>
  </Teleport>
</template>

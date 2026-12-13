<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { platform, type WorkspaceInfo, type SandboxPreview, type SandboxAction } from "../services/platform";

const props = defineProps<{ scope: string; pid: string; info: WorkspaceInfo | null; version: number;
  frozen: boolean; save: () => Promise<boolean>; test: string; running: boolean; output: string }>();
const emit = defineEmits<{ run: [command: string] }>();
const command = ref("");
const pending = ref(false), error = ref(""), shot = ref<SandboxPreview | null>(null);
const actions = ref<SandboxAction[]>([]);
const feedback = ref("");
const layers = computed(() => {
  const controls = shot.value?.controls ?? [];
  return [
    { image: true, controls: controls.filter(c => c.rect) },
    { image: false, controls: controls.filter(c => !c.rect) },
  ];
});
function position(control: SandboxPreview["controls"][number]) {
  if (!control.rect || !shot.value) return;
  const { x, y, width, height } = control.rect;
  return {
    left: x / shot.value.width * 100 + "%", top: y / shot.value.height * 100 + "%",
    width: width / shot.value.width * 100 + "%", height: height / shot.value.height * 100 + "%",
  };
}
async function render(action?: SandboxAction) {
  if (!platform?.live || pending.value || props.frozen) return;
  pending.value = true;
  error.value = "";
  try {
    if (!await props.save()) throw new Error("草稿尚未同步，无法构建此版本。");
    const replay = action ? [...actions.value, action] : [];
    if (action && props.version !== shot.value?.version) throw new Error("草稿已更新，请重新构建预览。");
    const label = action && shot.value?.controls.find(c => c.index === action.index)?.label;
    const view = await platform.preview(props.scope, props.pid, props.version, replay);
    if (!props.frozen) {
      shot.value = view;
      actions.value = replay;
      feedback.value = label ? `${action?.kind === "click" ? "已点击" : "已更新"}「${label}」` : "";
    }
  } catch (e) { error.value = (e as Error).message; }
  finally { pending.value = false; }
}
function enter(index: number, event: Event) {
  const value = (event.target as HTMLInputElement | HTMLSelectElement).value;
  void render({index, kind:"fill", value});
}
watch(() => props.frozen, locked => { if (locked) { shot.value = null; actions.value = []; } });
</script>
<template>
  <div class="personal-sandbox">
    <p v-if="info"><strong>个人工作区</strong> <code>{{ info.id }}</code> · {{ info.stack }} · 草稿 v{{ version }}</p>
    <p v-if="info && info.runner_status !== 'on_demand'" aria-live="polite">
      {{ { ready: "个人考试容器已就绪", preparing: "正在准备个人考试容器…", unavailable: info.runner_note, closed: "已交卷，个人考试容器已关闭或正在回收" }[info.runner_status] }}
    </p>
    <el-button v-if="['E1015','E1016'].includes(pid)" :loading="running" :disabled="frozen" @click="emit('run', '')">完整验证</el-button>
    <form v-else @submit.prevent="emit('run', command.trim())">
      <label>终端命令<input v-model="command" :placeholder="test" maxlength="500" :disabled="frozen || running" /></label>
      <el-button native-type="submit" :loading="running" :disabled="frozen">执行命令</el-button>
    </form>
    <pre v-if="output" class="terminal-output" tabindex="0" aria-label="终端输出">{{ output }}</pre>
    <template v-if="info?.preview_available">
      <div class="preview-actions">
        <strong>网页预览</strong>
        <span v-if="shot" role="status">草稿 v{{ shot.version }} · {{ pending ? "正在更新…" : shot.version !== version ? "已有新版本" : feedback || "已构建" }}</span>
        <el-button :loading="pending" :disabled="frozen || pending" @click="render()">{{ shot ? "重新构建" : "构建网页预览" }}</el-button>
      </div>
      <p v-if="error" role="alert">{{ error }}</p>
      <template v-if="shot && !frozen">
        <div v-for="layer in layers" :key="String(layer.image)" :class="layer.image ? 'preview-viewport' : 'preview-controls'" :aria-busy="pending">
          <img v-if="layer.image" :src="'data:image/png;base64,' + shot.image" :width="shot.width" :height="shot.height" alt="当前工程的网页预览" />
          <template v-for="control in layer.controls" :key="control.index + ':' + control.label">
            <button v-if="control.kind === 'button'" type="button" :style="position(control)" :disabled="pending"
              @click="render({index:control.index, kind:'click'})">{{ control.label }}</button>
            <label v-else-if="control.kind === 'select'" :style="position(control)"><span>{{ control.label }}</span><select :value="control.value" :disabled="pending" @change="enter(control.index, $event)">
              <option v-for="o in control.options" :key="o.value" :value="o.value">{{ o.label }}</option>
            </select></label>
            <label v-else :style="position(control)"><span>{{ control.label }}</span>
              <textarea v-if="control.inputType === 'textarea'" :value="control.value" :disabled="pending" maxlength="500" @change="enter(control.index, $event)" />
              <input v-else :type="['month','date','number','email','search'].includes(control.inputType) ? control.inputType : 'text'"
                :value="control.value" :disabled="pending" maxlength="500" @change="enter(control.index, $event)" @keydown.enter="($event.target as HTMLInputElement).blur()" />
            </label>
          </template>
        </div>
        <details v-if="shot.text"><summary>页面文字</summary><pre>{{ shot.text }}</pre></details>
      </template>
    </template>
  </div>
</template>
<style scoped>
.personal-sandbox {padding: .75rem 1rem; overflow: auto; max-height: 68vh; font-size: 13px}
.personal-sandbox p {margin: 0 0 .65rem}
.personal-sandbox form,.preview-actions,.preview-controls {display:flex; align-items:center; gap:.55rem; flex-wrap:wrap; margin-bottom:.65rem}
.personal-sandbox label {display:inline-flex; align-items:center; gap:.5rem}
.personal-sandbox input,.personal-sandbox select,.personal-sandbox textarea,.preview-controls button {font:inherit; color:inherit; border:1px solid #cbd5e1; border-radius:5px; padding:.35rem .5rem; background:white}
.personal-sandbox pre {white-space:pre-wrap; overflow-wrap:anywhere}
.terminal-output {max-height:12rem; overflow:auto; padding:.75rem 1rem; border-radius:8px; background:#f4f6fa; line-height:1.5}
.preview-actions {margin-top:1rem; padding-top:.75rem; border-top:1px solid #e4e9f1}
.preview-actions span {color:var(--muted)}
.preview-actions .el-button {margin-left:auto}
.preview-viewport {position:relative; max-width:960px; overflow:hidden; border:1px solid #d5dce6; border-radius:8px; background:white}
.preview-viewport img {display:block; width:100%; height:auto}
.preview-viewport > button,.preview-viewport > label {position:absolute; margin:0; padding:0; border:0; opacity:0}
.preview-viewport > button {font-size:0; cursor:pointer; background:transparent}
.preview-viewport > button:hover,.preview-viewport > button:focus-visible,.preview-viewport > label:focus-within {opacity:1; outline:2px solid #315dcc; outline-offset:-2px}
.preview-viewport label span {position:absolute; clip-path:inset(50%)}
.preview-viewport label :is(input,select,textarea) {width:100%; height:100%; min-width:0; box-sizing:border-box}
.preview-viewport[aria-busy="true"] {cursor:progress}
.preview-controls:not(:empty),.personal-sandbox details {margin-top:.6rem}
.personal-sandbox summary {cursor:pointer}
</style>

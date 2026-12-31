<script setup lang="ts">
import {
  ref,
  computed,
  watch,
  nextTick,
  onMounted,
  onBeforeUnmount,
  defineAsyncComponent,
} from "vue";
import { useRoute, useRouter, onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import RubricPanel from "../components/RubricPanel.vue";
import EvidenceFields from "../components/EvidenceFields.vue";
import Icon from "../components/Icon.vue";
import { computeHunkDiffs } from "../components/suggestionDiff";
import AgentActivity, { summarizeAgentActivity, type AgentActivityRecord } from "../components/AgentActivity.vue";
import ResizableWorkspace from "../components/ResizableWorkspace.vue";
import ProjectExplorer from "../components/ProjectFiles.vue";
import { state, userId } from "../store";
import CodeEditor from "../components/CodeEditor.vue";
import StudentSandbox from "../components/StudentSandbox.vue";
import { platform, type JobProgress } from "../services/platform";
import { api, isMock, ApiError, request } from "../services/api";
import { aiStrengthLabels, canUseAI, formatTime, validatePackagePath } from "../domain";
import { sameFiles, upgradeDraft } from "../project";
import { downloadProject } from "../projectArchive";
import type { Draft, ProjectFiles } from "../types";
const ChatMarkdown = defineAsyncComponent(() => import("../components/ChatMarkdown.vue"));
const route = useRoute(),
  router = useRouter();
const exam = computed(() => state.exams.find((e) => e.id === route.query.exam));
const problem = computed(() => {
  if (!exam.value) return state.problems.find(p => p.id === route.params.id);
  if (exam.value.participating === false) return;
  return exam.value.snapshots?.find(p => p.id === route.params.id);
});
const projectTags = computed(() => problem.value?.tags.filter(t => t !== problem.value?.type) || []);
const scope = exam.value?.id || "practice-" + route.params.id;
const key = userId() + ":" + scope + ":" + route.params.id;
const draftStore = platform?.live ? sessionStorage : localStorage;
const unsyncedKey = "codelab-unsynced-" + key;
function localDraft(storageKey: string): Draft | null {
  try {
    const saved = JSON.parse(draftStore.getItem(storageKey) || "null");
    if (saved) return upgradeDraft(saved);
  } catch { /* Ignore an incomplete browser write. */ }
  return null;
}
const confirmed = exam.value?.receipt
  ? exam.value.finalDrafts?.[String(route.params.id)]
  : platform?.live ? platform.draft : localDraft("codelab-draft-" + key);
const pendingDraft = exam.value?.receipt || (exam.value && platform?.examReadOnly) ? null : localDraft(unsyncedKey);
const initial = pendingDraft || confirmed;
const diverged = pendingDraft && pendingDraft.version !== (confirmed?.version || 0);
const upstream = computed(() => !!problem.value?.benchmark && problem.value.tags.includes("原仓实战"));
function workspaceFiles(draft?: Draft | null) {
  // Older practice drafts may predate the expanded upstream checkout.
  if (upstream.value && !exam.value) return { ...problem.value!.files, ...draft?.files };
  return { ...(draft?.files || problem.value?.files || {}) };
}
const files = ref<ProjectFiles>(workspaceFiles(initial));
const filePaths = computed(() => Object.keys(files.value));
const resumeVisible = ref(!!(platform?.live && initial && problem.value &&
  (initial.explanation?.trim() || initial.aiHistory?.length || !sameFiles(files.value, problem.value.files))));
const restartDialog = ref(false), wholeExam = ref(false), restarting = ref(false);
const editorGeneration = ref(0);
const studentSandbox = ref<InstanceType<typeof StudentSandbox> | null>(null);
const historyRows = ref<{version:number; updatedAt:string}[]>([]);
interface ChatMessage {
  role: string;
  text: string;
  time?: string;
  requestId?: string;
  activity?: AgentActivityRecord;
}
const runTask = ref<JobProgress | null>(null), aiTask = ref<JobProgress | null>(null);
const chatBody = ref<HTMLElement>();
const suggestions = ref<{ path: string; content: string; original: string }[]>([]);
const suggestionDiffs = computed(() => suggestions.value.flatMap(
  ({ path, original, content }) => computeHunkDiffs(path, original, content),
));
const explanation = ref(initial?.explanation || ""),
  version = ref(confirmed?.version || 0),
  file = ref(initial?.activeFile || problem.value?.entryFile || "README.md"),
  leftTab = ref("项目任务"),
  bottomTab = ref("项目检查"),
  saveState = ref(pendingDraft ? "已恢复本地修改" : initial ? "已同步到服务器" : "尚未保存"),
  readOnly = ref(false),
  offline = ref(!navigator.onLine),
  conflict = ref(!!diverged),
  confirming = ref(false),
  busy = ref(false),
  running = ref(false),
  output = ref(""),
  runShown = ref(false),
  message = ref(""),
  aiBusy = ref(false),
  showSuggestion = ref(false),
  chat = ref<ChatMessage[]>([...(initial?.aiHistory || [])]),
  receipt = ref(exam.value?.receipt || "");
const waitingForReply = computed(() => aiBusy.value && chat.value.at(-1)?.role === "user");
const lastSyncedAt = ref(confirmed?.updatedAt || "");
const sessionStatus = ref<"connected" | "disconnected" | "readonly">(platform?.examReadOnly ? "readonly" : "connected");
function sessionChanged(event: Event) {
  const detail = (event as CustomEvent<{examId: string; status: "connected" | "disconnected" | "readonly"}>).detail;
  if (detail.examId === exam.value?.id) sessionStatus.value = detail.status;
}
const visibleChat = computed<ChatMessage[]>(() => {
  if (!waitingForReply.value) return chat.value;
  const task = aiTask.value;
  return [...chat.value, {
    role: "assistant", text: "",
    activity: summarizeAgentActivity(task?.status || "pending", task?.events),
  }];
});

// Keep the start of a long answer in view if the reader was following the live turn.
function finishReply(text: string, status: "done" | "failed" | "cancelled") {
  const body = chatBody.value;
  const following = body && body.scrollHeight - body.scrollTop - body.clientHeight < 48;
  const task = aiTask.value;
  chat.value.push({
    role: "assistant", text, time: new Date().toISOString(),
    requestId: task?.id || (status === "done" ? "REQ-" + Date.now() : undefined),
    activity: summarizeAgentActivity(status, task?.events),
  });
  if (following) void nextTick(() => {
    const reply = body.querySelector<HTMLElement>(".chat-message:last-of-type");
    if (reply) body.scrollTop += Math.max(0, reply.getBoundingClientRect().top - body.getBoundingClientRect().top - 10);
  });
}
const sendShortcut = navigator.platform.includes("Mac") ? "⌘ + Enter" : "Ctrl + Enter";
const panes = [
  { id: "statement", label: "题目", icon: "book" },
  { id: "editor", label: "编辑器", icon: "code" },
  { id: "assistant", label: "AI 助手", icon: "sparkles" },
] as const;
const activePane = ref<(typeof panes)[number]["id"]>("editor");
const resultsOpen = ref(true);

function revealResults(tab: string) {
  adjustExplorer();
  activePane.value = "editor";
  resultsOpen.value = true;
  bottomTab.value = tab;
}

const narrowWorkspace = matchMedia("(max-width: 760px)");
const explorerOpen = ref(window.innerWidth >= 1180);
function adjustExplorer() {
  if (narrowWorkspace.matches) explorerOpen.value = false;
}
const openedFiles = ref([file.value]);
watch(file, (path) => {
  adjustExplorer();
  if (!openedFiles.value.includes(path)) openedFiles.value.push(path);
});
function closeFile(path: string) {
  if (openedFiles.value.length === 1) return;
  const index = openedFiles.value.indexOf(path);
  openedFiles.value = openedFiles.value.filter((p) => p !== path);
  if (file.value === path)
    file.value = openedFiles.value[Math.max(0, index - 1)];
}
async function resetFile() {
  try {
    await ElMessageBox.confirm("恢复当前文件的初始内容？", file.value);
    currentFile.value = problem.value!.files[file.value];
  } catch {}
}
const session = crypto.randomUUID(),
  lockKey = "codelab-lock-" + userId() + ":" + scope;
let saveTimer: ReturnType<typeof setTimeout>;
let tick: ReturnType<typeof setInterval>;
let heartbeat: ReturnType<typeof setInterval>;
let periodicSave: ReturnType<typeof setInterval>;
let savePromise: Promise<boolean> | null = null;
const baseNow = () => {
  if (isMock && exam.value?.id === "exam-1") {
    const k = "codelab-demo-clock";
    let origin = Number(sessionStorage.getItem(k));
    if (!origin) {
      origin = Date.now();
      sessionStorage.setItem(k, String(origin));
    }
    return Date.parse("2026-10-31T14:29:00+08:00") + Date.now() - origin;
  }
  return platform?.serverNow ?? Date.now();
};
const now = ref(baseNow());
const remaining = computed(() =>
  exam.value
    ? Math.max(
        0,
        Math.ceil((Date.parse(exam.value.end) - now.value) / 1000),
      )
    : 0,
);
const timeText = computed(() =>
  [
    Math.floor(remaining.value / 3600),
    Math.floor(remaining.value / 60) % 60,
    remaining.value % 60,
  ]
    .map((v) => String(v).padStart(2, "0"))
    .join(":"),
);
const frozen = computed(
  () =>
    confirming.value || restarting.value || conflict.value || readOnly.value || !!receipt.value || (!!exam.value && remaining.value <= 0),
);
const changingDraft = computed(() => frozen.value || offline.value || aiBusy.value || busy.value || running.value);
const currentFile = computed({
  get: () => files.value[file.value] || "",
  set: (value: string) => {
    files.value[file.value] = value;
  },
});
async function addFile() {
  try {
    const { value } = await ElMessageBox.prompt(
      "输入相对项目根目录的路径",
      "新建文件",
      {
        inputPlaceholder: "tests/acceptance.test.ts",
        inputValidator: (v) =>
          (!!v &&
            validatePackagePath(v) &&
            !v.endsWith("/") &&
            !(v in files.value)) ||
          "路径无效或文件已存在",
      },
    );
    files.value[value] = "";
    file.value = value;
  } catch {}
}
function exportProject() {
  downloadProject(
    problem.value!.repository,
    files.value,
    explanation.value,
    chat.value,
  );
}
const usage = computed(
  () => state.aiUsage[userId() + ":" + scope] || { requests: 0, tokens: 0 },
);
async function refreshUsage() {
  if (!platform?.live) return;
  try { state.aiUsage[userId() + ":" + scope] = await platform.usage(scope); }
  catch { /* Refresh on next entry. */ }
}
const modelLabel = computed(() => usage.value.model || exam.value?.model ||
  (platform?.live ? "未配置模型" : "course-coder-v1"));
const requestLimit = computed(() => exam.value?.requests ?? 40);
const tokenLimit = computed(() => exam.value?.tokens ?? 60000);
const aiAllowed = computed(() =>
  !offline.value && usage.value.available !== false && canUseAI(
    usage.value.requests,
    usage.value.tokens,
    requestLimit.value,
    tokenLimit.value,
  ),
);
function acquire() {
  if (platform?.live && exam.value) { readOnly.value = platform.examReadOnly; return; }
  const l = JSON.parse(localStorage.getItem(lockKey) || "null");
  if (l && l.session !== session && Date.now() - l.time < 8000) {
    readOnly.value = true;
    return;
  }
  readOnly.value = false;
  localStorage.setItem(lockKey, JSON.stringify({ session, time: Date.now() }));
}
let revision = 0;
let synced = !confirmed || pendingDraft ? -1 : 0;
let localTimer: ReturnType<typeof setTimeout>;
function snapshot(): Draft {
  return {
    files: { ...files.value }, activeFile: file.value, aiHistory: JSON.parse(JSON.stringify(chat.value)),
    explanation: explanation.value, version: version.value, updatedAt: "",
  };
}
function keepLocal() {
  clearTimeout(localTimer);
  if (frozen.value || revision === synced || conflict.value) return;
  try {
    draftStore.setItem(unsyncedKey, JSON.stringify(snapshot()));
    if (offline.value) saveState.value = "已保存到本地";
  } catch {
    saveState.value = "本地空间不足，请下载草稿";
  }
}
async function saveDraft(): Promise<boolean> {
  const sent = revision;
  const outgoing = snapshot();
  saveState.value = "保存中…";
  try {
    const result = await api.saveDraft(key, outgoing);
    version.value = result.version;
    lastSyncedAt.value = result.updatedAt;
    synced = sent;
    if (revision === sent) {
      draftStore.removeItem(unsyncedKey);
      saveState.value = isMock ? "已保存" : "已同步到服务器";
    } else {
      keepLocal();
      saveState.value = "有未保存修改";
    }
    return true;
  } catch (e) {
    saveState.value = (e as Error).message;
    keepLocal();
    if (e instanceof ApiError && e.status === 409 && e.message.includes("草稿")) conflict.value = true;
    return false;
  }
}
async function save(): Promise<boolean> {
  if (frozen.value || conflict.value) return false;
  if (revision === synced) return true;
  if (offline.value) { keepLocal(); return false; }
  if (!savePromise) savePromise = saveDraft().finally(() => { savePromise = null; });
  return savePromise;
}
async function saveCurrent(): Promise<boolean> {
  clearTimeout(saveTimer);
  do {
    if (!await save()) return false;
  } while (revision !== synced);
  return true;
}
watch([files, explanation, chat, file], () => {
  if (frozen.value || conflict.value) return;
  resumeVisible.value = false;
  revision++;
  saveState.value = "有未保存修改";
  clearTimeout(saveTimer);
  clearTimeout(localTimer);
  if (offline.value) keepLocal();
  else {
    localTimer = setTimeout(keepLocal, 200);
    saveTimer = setTimeout(save, 800);
  }
}, { deep: true, flush: "sync" });
async function keepMyChanges() {
  if (!conflict.value || readOnly.value) return;
  try {
    const remote = await request<Draft>("GET", "/drafts/" + encodeURIComponent(key));
    await ElMessageBox.confirm("当前草稿将保存为新版本，原版本仍可从历史恢复。", "保留我的修改", {
      confirmButtonText: "保存为新版本", cancelButtonText: "取消",
    });
    version.value = remote.version;
    conflict.value = false;
    await saveCurrent();
  } catch (e) {
    if (e instanceof Error) ElMessage.error(e.message);
  }
}
async function restore() {
  try {
    await ElMessageBox.confirm("用服务器上的版本替换当前草稿？", "恢复草稿", {
      confirmButtonText: "使用服务器版本", cancelButtonText: "取消",
    });
    draftStore.removeItem(unsyncedKey);
    location.reload();
  } catch { return; }
}
async function refreshHistory() {
  revealResults("草稿历史");
  if (!platform?.live) return;
  try { historyRows.value = await platform.versions(key); }
  catch (e) { ElMessage.error((e as Error).message); }
}
function loadDraft(draft: Draft, status: string) {
  files.value = workspaceFiles(draft);
  file.value = draft.activeFile;
  openedFiles.value = [file.value];
  explanation.value = draft.explanation;
  version.value = draft.version;
  chat.value = draft.aiHistory || [];
  suggestions.value = [];
  message.value = output.value = "";
  runShown.value = resumeVisible.value = false;
  aiTask.value = runTask.value = null;
  editorGeneration.value++;
  clearTimeout(saveTimer);
  clearTimeout(localTimer);
  synced = revision;
  draftStore.removeItem(unsyncedKey);
  saveState.value = status;
}
function openRestart() {
  wholeExam.value = false;
  restartDialog.value = true;
}
async function restart() {
  const p = problem.value, paper = exam.value;
  if (!platform?.live || !p || changingDraft.value) return;
  const all = !!paper && wholeExam.value;
  if (all && paper.problemIds.some(id => id !== p.id && localDraft(
    "codelab-unsynced-" + userId() + ":" + scope + ":" + id
  ))) return ElMessage.warning("其他题目还有未同步的修改，请先保存后再重做整卷。");
  if (!await saveCurrent()) return ElMessage.warning("请先同步当前草稿。");
  if (changingDraft.value) return;
  restarting.value = true;
  try {
    const versions = all ? (await platform.answerSummary(paper.id)).versions : {};
    versions[p.id] = version.value;
    const result = await platform.restartDraft(key, p.version, versions, all);
    loadDraft({ files: p.files, activeFile: p.entryFile, explanation: "", aiHistory: [],
      version: result.versions[p.id], updatedAt: "" }, "已恢复初始项目");
    revealResults("项目检查");
    restartDialog.value = false;
    ElMessage.success("已从头开始，原作答可在草稿历史中恢复");
    if (all && p.id !== paper.problemIds[0])
      await router.replace({ path: "/workspace/" + paper.problemIds[0], query: { exam: paper.id } });
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      restartDialog.value = false;
      if (error.message.includes("草稿版本冲突")) conflict.value = true;
    }
    ElMessage.error((error as Error).message);
  } finally {
    restarting.value = false;
  }
}
async function restoreVersion(target: number) {
  if (!platform?.live || changingDraft.value) return;
  try {
    await ElMessageBox.confirm("当前内容会先保存，恢复后仍可在历史中找到。", "恢复草稿版本");
  } catch { return; }
  if (!await saveCurrent()) return ElMessage.warning("当前内容尚未保存，无法恢复。");
  try {
    const restored = await platform.restoreDraft(key, target, version.value);
    loadDraft(restored, "已恢复到历史版本");
    await refreshHistory();
  } catch (e) { ElMessage.error((e as Error).message); }
}
async function stopJob(task: JobProgress | null) {
  if (!task || !platform?.live) return;
  try { await platform.cancelJob(task.id); }
  catch (e) { ElMessage.error((e as Error).message); }
}
async function run(command = "", inSandbox = false, signal?: AbortSignal) {
  if (!problem.value || frozen.value || running.value) return;
  running.value = true;
  if (!inSandbox) revealResults("项目检查");
  runTask.value = null;
  let cancelled = false;
  const cancel = () => {
    if (!cancelled && runTask.value) {
      cancelled = true;
      void stopJob(runTask.value);
    }
  };
  signal?.addEventListener("abort", cancel, { once: true });
  try {
    let r;
    const update = (task: JobProgress) => {
      runTask.value = task;
      if (signal?.aborted) cancel();
    };
    if (platform?.live && upstream.value) r = await platform.fullCheck(problem.value.id, files.value, update);
    else if (platform?.live) r = await platform.runCommand(problem.value.id, files.value, command, update);
    else r = await api.run(problem.value.id, files.value);
    output.value = r.message;
    runShown.value = true;
  } catch (e) {
    output.value = (e as Error).message;
    runShown.value = true;
  } finally {
    signal?.removeEventListener("abort", cancel);
    running.value = false;
  }
  return output.value;
}
async function submit() {
  if (!problem.value || frozen.value || busy.value) return;
  if (!Object.values(files.value).some((text) => text.trim()))
    return ElMessage.warning("请先编写项目文件");
  busy.value = true;
  try {
    if (!await saveCurrent()) return ElMessage.warning("草稿尚未同步，暂不能提交项目。");
    const frozenFiles = { ...files.value };
    const history = chat.value.map(({role, text}) => ({role, text}));
    const retryStore = "codelab-submit-" + key;
    const previous = JSON.parse(sessionStorage.getItem(retryStore) || "null");
    const token = previous?.version === version.value ? previous.token : crypto.randomUUID();
    sessionStorage.setItem(retryStore, JSON.stringify({version: version.value, token}));
    const s = await api.submit(
      problem.value.id,
      frozenFiles,
      explanation.value,
      token,
      exam.value?.id,
      history,
    );
    sessionStorage.removeItem(retryStore);
    if (exam.value) {
      ElMessage.success("项目已提交，完成全部题目后请交卷");
    } else router.push("/reports/" + s.id);
  } catch (e) {
    if (problem.value.requiresHumanReview && (e as Error).message.includes("验证说明")) revealResults("验证说明");
    ElMessage.error((e as Error).message);
  } finally {
    busy.value = false;
  }
}
async function ask(analysisOnly = false) {
  if (!message.value.trim() || aiBusy.value || !aiAllowed.value || frozen.value)
    return;
  const prompt = message.value;
  const originalFiles = { ...files.value };
  suggestions.value = [];
  message.value = "";
  chat.value.push({
    role: "user",
    text: prompt,
    time: new Date().toISOString(),
  });
  aiBusy.value = true;
  aiTask.value = null;
  void nextTick(() => { if (chatBody.value) chatBody.value.scrollTop = chatBody.value.scrollHeight; });
  try {
    const r = platform?.live ? await platform.askProject(problem.value!.id, originalFiles, prompt, file.value,
      task => { aiTask.value = task; }, analysisOnly) : await api.ai(
      prompt,
      originalFiles,
      scope,
      problem.value!.id,
      file.value,
    );
    finishReply(r.text, "done");
    const changes = r.changes ?? (r.file && r.suggestion ? { [r.file]: r.suggestion } : {});
    suggestions.value = Object.entries(changes).map(([path, content]) => ({
      path, content, original: originalFiles[path],
    }));
    const u = usage.value;
    state.aiUsage[userId() + ":" + scope] = {
      ...u,
      requests: u.requests + 1,
      tokens: u.tokens + r.tokens,
    };
  } catch (e) {
    const stopped = (aiTask.value as JobProgress | null)?.status === "cancelled";
    finishReply(stopped ? "本次回复已停止。" : "请求失败：" + (e as Error).message,
      stopped ? "cancelled" : "failed");
  } finally {
    await refreshUsage();
    aiBusy.value = false;
  }
}
function applySuggestions() {
  if (frozen.value || !suggestions.value.length) return;
  const pending = suggestions.value;
  showSuggestion.value = false;
  suggestions.value = [];
  if (pending.some(change => files.value[change.path] !== change.original)) {
    ElMessage.warning("建议涉及的文件已被修改，请重新提问以保留最新代码");
    return;
  }
  files.value = { ...files.value, ...Object.fromEntries(pending.map(change => [change.path, change.content])) };
  file.value = pending[0].path;
  ElMessage.success("已应用建议");
}
let nextAutoAttempt = 0;
async function handIn(auto = false) {
  const paper = exam.value;
  if (!paper || receipt.value || busy.value || readOnly.value || offline.value) return;
  if (auto && baseNow() < nextAutoAttempt) return;
  if (auto) nextAutoAttempt = baseNow() + 10000;
  busy.value = true;
  try {
    let versions: Record<string, number> | undefined;
    if (!auto) {
      if (!await saveCurrent()) return ElMessage.warning("请先同步草稿再交卷");
      confirming.value = true;
      let message = "交卷后无法继续修改。";
      if (platform?.live) {
        const summary = await platform.answerSummary(paper.id);
        const missing = summary.items.filter(item => item.missing.length);
        if (missing.length) {
          revealResults("验证说明");
          await ElMessageBox.alert(missing.map(item => item.title + " · " + item.missing.join("、")).join("\n"),
            "请补全验证说明", { confirmButtonText: "继续作答" }).catch(() => {});
          return;
        }
        versions = summary.versions;
        const blank = summary.items.flatMap((item, i) => item.answered ? [] : [i + 1]);
        message = "已作答 " + (summary.items.length - blank.length) + " / " + summary.items.length
          + (blank.length ? "，第 " + blank.join("、") + " 题未作答。" : "。") + message;
      }
      try {
        await ElMessageBox.confirm(message, "确认交卷", {
          confirmButtonText: "确认交卷", cancelButtonText: "继续作答", type: "warning",
        });
      } catch { return; }
    }
    const drafts: Record<string, Draft> = {};
    if (isMock) {
      for (const id of paper.problemIds) {
        const draft = localDraft("codelab-draft-" + userId() + ":" + scope + ":" + id);
        if (draft) drafts[id] = draft;
      }
    }
    const sheet = await api.handIn(paper.id, drafts, auto ? { auto: true } : { versions });
    receipt.value = sheet.receipt;
    ElMessage.success(auto ? "考试已结束，已自动交卷" : "交卷成功");
  } catch (e) {
    if (!auto) ElMessage.error((e as Error).message);
    else saveState.value = "正在确认交卷结果";
  } finally {
    confirming.value = false;
    busy.value = false;
  }
}
async function beforeChange() {
  clearTimeout(saveTimer);
  if (!frozen.value) {
    if (!await saveCurrent()) {
      try {
        await ElMessageBox.confirm(
          "有尚未同步的草稿。建议先下载保留，是否仍要离开？",
          "草稿未同步",
        );
      } catch {
        return false;
      }
    }
  }
}
async function returnToCourse() {
  const path = exam.value ? "/exams/" + encodeURIComponent(exam.value.id) : "/problems";
  if (window.name.startsWith("codelab-workspace-") && window.opener && !window.opener.closed) {
    if (await beforeChange() === false) return;
    window.opener.focus();
    window.close();
  } else {
    await router.push(path);
  }
}
function releasePracticeLock() {
  const lock = JSON.parse(localStorage.getItem(lockKey) || "null");
  if (lock?.session === session) localStorage.removeItem(lockKey);
}
onBeforeRouteLeave(beforeChange);
onBeforeRouteUpdate(beforeChange);
function online() {
  offline.value = !navigator.onLine;
  if (offline.value) keepLocal();
  else if (exam.value && !remaining.value) void handIn(true);
  else void saveCurrent();
}
function storage(e: StorageEvent) {
  if (e.key === lockKey) acquire();
}
function keyboardSave(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    if (!frozen.value) void saveCurrent();
  }
}
function leave(e: BeforeUnloadEvent) {
  if (!frozen.value && revision !== synced && !conflict.value) {
    keepLocal();
    e.preventDefault();
    e.returnValue = "";
  }
}
onMounted(() => {
  acquire();
  narrowWorkspace.addEventListener("change", adjustExplorer);
  window.addEventListener("pagehide", releasePracticeLock);
  periodicSave = setInterval(() => { if (revision !== synced && !offline.value) void save(); }, 15000);
  heartbeat = setInterval(acquire, 3000);
  tick = setInterval(() => {
    now.value = baseNow();
    if (exam.value && remaining.value === 0 && !receipt.value) handIn(true);
  }, 1000);
  window.addEventListener("online", online);
  window.addEventListener("codelab-exam-session", sessionChanged);
  window.addEventListener("focus", refreshUsage);
  window.addEventListener("offline", online);
  window.addEventListener("storage", storage);
  window.addEventListener("beforeunload", leave);
  window.addEventListener("keydown", keyboardSave, true);
  if (pendingDraft && confirmed && sameFiles(pendingDraft.files, confirmed.files)
      && pendingDraft.explanation === confirmed.explanation
      && JSON.stringify(pendingDraft.aiHistory) === JSON.stringify(confirmed.aiHistory)) {
    conflict.value = false;
    synced = revision;
    draftStore.removeItem(unsyncedKey);
    saveState.value = "已同步到服务器";
  }
  if (problem.value && !frozen.value && !conflict.value) void save();
});
onBeforeUnmount(() => {
  clearTimeout(localTimer);
  clearInterval(periodicSave);
  clearInterval(tick);
  clearInterval(heartbeat);
  clearTimeout(saveTimer);
  narrowWorkspace.removeEventListener("change", adjustExplorer);
  window.removeEventListener("pagehide", releasePracticeLock);
  releasePracticeLock();
  window.removeEventListener("online", online);
  window.removeEventListener("codelab-exam-session", sessionChanged);
  window.removeEventListener("focus", refreshUsage);
  window.removeEventListener("offline", online);
  window.removeEventListener("storage", storage);
  window.removeEventListener("beforeunload", leave);
  window.removeEventListener("keydown", keyboardSave, true);
});
</script>
<template>
  <el-empty v-if="!problem" description="题目不存在或无权访问" /><template
    v-else
    ><div class="work-toolbar">
      <div>
        <button
          class="icon-btn"
          :aria-label="exam ? '返回考试详情' : '返回题库'"
          @click="returnToCourse"
        >
          <Icon name="back" /></button
        ><b :title="problem.title">{{ problem.title }}</b
        ><span class="tag blue">{{ exam ? "考试模式" : "自由练习" }}</span
        ><el-select
          v-if="exam"
          :model-value="problem.id"
          style="width: 150px"
          aria-label="切换考试题目"
          @change="
            (v: string) => router.push('/workspace/' + v + '?exam=' + exam!.id)
          "
          ><el-option
            v-for="(id, i) in exam.problemIds"
            :key="id"
            :label="'第 ' + (i + 1) + ' 题 · ' + id"
            :value="id"
        /></el-select>
      </div>
      <div>
        <span v-if="exam" class="countdown"
          ><Icon name="clock" :size="16" />{{ timeText }} </span
        ><el-button v-if="platform?.live" @click="studentSandbox?.openTerminal()">个人沙箱</el-button><el-button :loading="running" :disabled="frozen" @click="run()"
          ><Icon name="play" :size="15" />{{ upstream ? "完整验证" : "检查项目" }}</el-button
        ><el-button
          type="primary"
          :loading="busy"
          :disabled="frozen"
          @click="submit"
          ><Icon name="send" :size="15" />提交项目</el-button
        ><el-button
          v-if="exam"
          type="primary"
          plain
          :disabled="frozen || busy || conflict || offline"
          @click="handIn(false)"
          >交卷</el-button
        >
      </div>
    </div>
    <div v-if="exam && !receipt && sessionStatus !== 'connected'" class="work-notice" role="status">
      {{ sessionStatus === 'readonly' ? '考试会话当前不可写，请检查是否已交卷或在其他窗口作答。' : '考试会话续期失败，正在重试。请留意保存状态。' }}
    </div>
    <div v-if="offline || conflict || readOnly || receipt" class="work-notice">
      <Icon name="warning" :size="16" />{{
        receipt
          ? "交卷完成 · " + receipt
          : readOnly
            ? "另一页面正在编辑，本页面只读"
            : conflict
              ? "草稿版本冲突，请选择要保留的版本"
              : "网络已断开，本地修改尚未同步"
      }}<button v-if="conflict && platform?.live" class="text-link" @click="keepMyChanges">保留我的修改</button>
      <button v-if="conflict" class="text-link" @click="restore">
        使用服务器版本</button
      ><button class="text-link" @click="exportProject">{{ receipt ? "下载答卷" : "下载当前草稿" }}</button>
    </div>

    <div v-else-if="resumeVisible && !frozen" class="resume-strip" role="region" aria-label="上次作答">
      <span><Icon name="clock" :size="16" /><b>已恢复上次作答</b>
        <time v-if="initial?.updatedAt" :datetime="initial.updatedAt">{{ formatTime(initial.updatedAt) }}</time>
      </span>
      <div>
        <el-button size="small" :disabled="changingDraft" @click="openRestart">从头开始</el-button>
        <el-button size="small" type="primary" @click="resumeVisible = false">继续作答</el-button>
      </div>
    </div>

    <div class="pane-switcher" role="group" aria-label="工作台视图">
      <button v-for="pane in panes" :key="pane.id" :aria-pressed="activePane === pane.id"
        @click="activePane = pane.id">
        <Icon :name="pane.icon" :size="16" />{{ pane.label }}
      </button>
    </div>
    <ResizableWorkspace :data-pane="activePane"
      ><template #statement>
        <section class="work-statement">
          <div class="work-tabs">
            <button
              v-for="t in ['项目任务', '验收标准', '评分量规']"
              :key="t"
              :class="{ active: leftTab === t }"
              @click="leftTab = t"
            >
              {{ t }}
            </button>
          </div>
          <div v-if="leftTab === '项目任务'" class="statement-body">
            <div class="inline-tags">
              <span class="tag blue">{{ problem.type }}</span
              ><span class="tag gray">{{ problem.difficulty }}</span
              ><span v-for="label in projectTags" :key="label" class="tag gray">{{ label }}</span
              ><span class="muted tiny"
                >{{ problem.id }} · {{ problem.version }}</span
              >
            </div>
            <h2>{{ problem.title }}</h2>
            <p>{{ problem.description }}</p>
            <h3>需求清单</h3>
            <ol class="project-requirements">
              <li v-for="r in problem.requirements" :key="r">{{ r }}</li>
            </ol>
            <h3>交付物</h3>
            <ul class="constraint-list">
              <li v-for="d in problem.deliverables" :key="d">{{ d }}</li>
            </ul>
            <h3>工程约束</h3>
            <ul class="constraint-list">
              <li v-for="c in problem.constraints" :key="c">{{ c }}</li>
            </ul>
            <h3>开发环境</h3>
            <p>{{ problem.stack }}<template v-if="problem.codeLines"> · {{ problem.codeLines.toLocaleString() }}行源码</template> · 建议{{ problem.duration }}分钟</p>
            <div v-if="!upstream" class="code-sample">
              <code>{{
                [
                  problem.commands.setup,
                  problem.commands.test,
                  problem.commands.start,
                ]
                  .filter(Boolean)
                  .join("\n")
              }}</code>
            </div>
            <details class="source-details">
              <summary>题目来源</summary>
              <p>{{ problem.source }}</p>
              <template v-if="problem.benchmark">
                <p>{{ problem.benchmark.instanceId }} · 上游人工估时 {{ problem.benchmark.difficulty }} · {{ problem.benchmark.license }}</p>
                <ul>
                  <li v-if="problem.benchmark.issue && !exam"><a :href="'https://github.com/' + problem.benchmark.repo + '/issues/' + problem.benchmark.issue" target="_blank" rel="noopener noreferrer">完整原题 #{{ problem.benchmark.issue }}</a></li>
                  <li><a :href="'https://codeload.github.com/' + problem.benchmark.repo + '/zip/' + problem.benchmark.baseCommit" target="_blank" rel="noopener noreferrer">下载完整原仓基线 {{ problem.benchmark.baseCommit.slice(0, 12) }}</a></li>
                </ul>
              </template>
            </details>
          </div>
          <div v-else-if="leftTab === '验收标准'" class="statement-body">
            <h2>验收场景</h2>
            <article
              v-for="a in problem.acceptance"
              :key="a.id"
              class="acceptance-card"
            >
              <span class="tag blue">{{ a.id }}</span>
              <h3>{{ a.scenario }}</h3>
              <p>{{ a.expected }}</p>
            </article>
          </div>
          <RubricPanel v-else :weights="problem.weights" :verified="problem.verifiedTests" />
        </section></template
      ><template #editor>
        <section class="work-code">
          <div class="editor-top">
            <span
              ><button
                class="icon-btn"
                aria-label="切换文件资源管理器"
                :aria-pressed="explorerOpen"
                @click="explorerOpen = !explorerOpen"
              >
                <Icon name="folder" :size="16" /></button
              >工作区</span
            ><button class="text-link" @click="exportProject">
              <Icon name="download" :size="14" />导出项目
            </button>
          </div>
          <div
            class="project-editor-layout"
            :class="{ 'explorer-hidden': !explorerOpen }"
          >
            <ProjectExplorer
              v-if="explorerOpen"
              :paths="filePaths"
              v-model="file"
              :repository="problem.repository"
              :read-only="frozen"
              @create="addFile"
            />
            <div class="project-editor-main">
              <div
                class="editor-open-tabs"
                role="tablist"
                aria-label="已打开文件"
              >
                <div
                  v-for="path in openedFiles"
                  :key="path"
                  class="editor-file-tab"
                  :class="{ active: file === path }"
                >
                  <button
                    role="tab"
                    :aria-selected="file === path"
                    :title="path"
                    @click="file = path"
                  >
                    <Icon name="file" :size="13" />{{
                      path.split("/").pop()
                    }}</button
                  ><button
                    :aria-label="'关闭 ' + path"
                    :disabled="openedFiles.length === 1"
                    @click="closeFile(path)"
                  >
                    <Icon name="close" :size="12" />
                  </button>
                </div>
              </div>
              <div class="editor-breadcrumb">
                <span>{{ file }}</span
                ><button
                  class="icon-btn"
                  aria-label="恢复当前文件"
                  :disabled="frozen || !(file in problem.files)"
                  @click="resetFile"
                >
                  <Icon name="refresh" :size="14" />
                </button>
              </div>
              <CodeEditor
                :key="editorGeneration"
                v-model="currentFile"
                :file-name="file"
                :read-only="frozen"
              />
              <div class="editor-status">
                <span
                  ><Icon
                    :name="conflict || offline ? 'warning' : 'success'"
                    :size="12"
                  />{{ saveState }}<span v-if="lastSyncedAt" :title="(isMock ? '上次保存时间 ' : '上次同步时间 ') + formatTime(lastSyncedAt)"> · {{ formatTime(lastSyncedAt) }}</span></span
                ><span
                  >UTF-8 · v{{ version }}
                  <button class="text-link tiny" :disabled="frozen" @click="saveCurrent">
                    保存
                  </button></span
                >
              </div>
              <div class="results-panel" :class="{ collapsed: !resultsOpen }">
                <div class="work-tabs">
                  <button
                    v-for="t in platform?.live ? ['项目检查', '验证说明', '草稿历史'] : ['项目检查', '验证说明']"
                    :key="t"
                    :class="{ active: resultsOpen && bottomTab === t }"
                    :aria-pressed="resultsOpen && bottomTab === t"
                    @click="t === '草稿历史' ? refreshHistory() : revealResults(t)"
                  >
                    {{ t }}
                  </button>
                  <button class="results-toggle" :aria-expanded="resultsOpen"
                    :aria-label="resultsOpen ? '收起结果面板' : '展开结果面板'" @click="resultsOpen = !resultsOpen">
                    <Icon name="down" :size="16" />
                  </button>
                </div>
                <div v-if="bottomTab === '项目检查'" class="run-output">
                  <div v-if="!runShown && !running" class="empty-console">
                    <Icon name="terminal" :size="25" /><span
                      >检查项目文件，查看测试命令</span
                    >
                  </div>
                  <p v-else-if="running">正在请求运行服务…
                    <button v-if="runTask" class="text-link" @click="stopJob(runTask)">停止运行</button>
                  </p>
                  <template v-else>
                    <pre>{{ output }}</pre>
                  </template>
                </div>
                <div v-else-if="bottomTab === '草稿历史'" class="run-output">
                  <button v-if="!frozen && !resumeVisible" class="text-link" :disabled="changingDraft"
                    @click="openRestart"><Icon name="refresh" :size="13" />从头开始</button>
                  <p v-if="!historyRows.length">暂无已保存的版本</p>
                  <p v-for="row in historyRows" :key="row.version">v{{ row.version }} · {{ new Date(row.updatedAt).toLocaleTimeString() }}
                    <button class="text-link" v-if="row.version !== version" :disabled="changingDraft" @click="restoreVersion(row.version)">恢复此版本</button>
                  </p>
                </div>
                <div v-else class="explanation-editor">
                  <EvidenceFields v-if="problem.requiresHumanReview" v-model="explanation" :disabled="frozen" />
                  <el-input v-else
                    v-model="explanation"
                    type="textarea"
                    :rows="5"
                    :disabled="frozen"
                    placeholder="记录需求拆解、设计取舍、测试结果，以及采纳或拒绝 AI 建议的依据。"
                  />
                </div>
              </div>
            </div>
          </div></section></template
      ><template #assistant>
        <aside class="work-ai">
          <div class="ai-header">
            <span class="icon-tile"><Icon name="sparkles" :size="19" /></span>
            <div>
              <b>AI 编程助手</b>
              <small>{{ modelLabel }}</small>
              <small v-if="usage.strength">{{ aiStrengthLabels[usage.strength] }}</small>
            </div>
            <span v-if="aiAllowed" class="online-dot" />
          </div>
          <div class="ai-budget">
            <div>
              <span>{{ requestLimit === 0 ? "本场调用次数" : exam ? "本场剩余额度" : "本次剩余额度" }}</span>
              <b v-if="requestLimit === 0">已用 {{ usage.requests.toLocaleString() }} 次 · 无上限</b>
              <b v-else>{{ Math.max(0, requestLimit - usage.requests) }} / {{ requestLimit }} 次</b>
            </div>
            <el-progress v-if="requestLimit > 0"
              :percentage="Math.min(100, (usage.requests / requestLimit) * 100)"
              :show-text="false"
              :stroke-width="4"
            /><small
              >Token {{ usage.tokens.toLocaleString() }} /
              {{ tokenLimit === 0 ? "无上限" : tokenLimit.toLocaleString() }}</small
            >
          </div>
          <div ref="chatBody" class="chat-body">
            <div class="ai-intro" v-if="!chat.length">
              <span class="ai-spark"><Icon name="sparkles" :size="26" /></span>

              <button
                v-for="q in [
                  '阅读项目，梳理调用链与改动范围',
                  '把验收标准转为测试计划',
                  '审查当前文件的缺陷与副作用',
                ]"
                :key="q"
                class="suggestion-prompt"
                :disabled="frozen || !aiAllowed || aiBusy"
                @click="
                  message = q;
                  ask(true);
                "
              >
                {{ q }}<Icon name="arrow" :size="14" />
              </button>
            </div>
            <div
              v-for="(m, i) in visibleChat"
              :key="i"
              class="chat-message"
              :class="m.role"
            >
              <small>{{ m.role === "user" ? "你" : "AI 助手" }}</small>
              <AgentActivity v-if="m.activity" :activity="m.activity" />
              <ChatMarkdown v-if="m.role === 'assistant' && m.text" :content="m.text" />
              <p v-else-if="m.text">{{ m.text }}</p>
              <details v-if="m.requestId" class="request-details">
                <summary>调用详情</summary>
                <span
                  >{{ m.requestId }} · {{ modelLabel }} ·
                  {{ m.time }}</span
                >
              </details>
            </div>
            <el-button
              v-if="suggestions.length"
              :disabled="frozen"
              size="small"
              @click="showSuggestion = true"
              >预览文件建议</el-button
            >
          </div>
          <div class="chat-input">
            <el-input
              v-model="message"
              type="textarea"
              :rows="3"
              :disabled="!aiAllowed || frozen"
              :placeholder="
                aiAllowed ? '描述你的问题…' : offline || usage.available === false ? 'AI 暂不可用' : '本次额度已用尽'
              "
              @keydown.ctrl.enter.prevent="ask()"
              @keydown.meta.enter.prevent="ask()"
            />
            <div>
              <span>{{ sendShortcut }} 发送</span
              ><button v-if="waitingForReply && aiTask" type="button" class="stop-reply"
                aria-label="停止本次回复" title="停止本次回复" @click="stopJob(aiTask)">
                <span aria-hidden="true"></span>
              </button><el-button v-else
                type="primary"
                circle
                :loading="aiBusy"
                :disabled="!message.trim() || !aiAllowed || frozen"
                aria-label="发送 AI 消息"
                @click="ask()"
                ><Icon name="arrow" :size="16"
              /></el-button>
            </div>
          </div></aside
      ></template>
    </ResizableWorkspace>
    <el-dialog v-model="restartDialog" title="从头开始" width="min(420px, 92vw)"
      :close-on-click-modal="false" :close-on-press-escape="!restarting" :show-close="!restarting">
      <el-radio-group v-if="exam && exam.problemIds.length > 1" v-model="wholeExam" aria-label="重做范围" :disabled="restarting">
        <el-radio-button :value="false">只重做本题</el-radio-button>
        <el-radio-button :value="true">重做整卷（{{ exam.problemIds.length }}题）</el-radio-button>
      </el-radio-group>
      <div class="restart-summary">
        <p>{{ wholeExam ? "所有题目" : "本题" }}将恢复初始代码，并清空验证说明和AI对话。可在「草稿历史」中恢复原作答。</p>
        <p>{{ exam ? "考试计时、" : "" }}已用额度和提交记录保持不变。</p>
      </div>
      <template #footer>
        <el-button :disabled="restarting" @click="restartDialog = false" class="restart-cancel">取消</el-button>
        <el-button type="primary" :loading="restarting" :disabled="changingDraft" @click="restart">
          {{ wholeExam ? "确认重做整卷" : "确认从头开始" }}
        </el-button>
      </template>
    </el-dialog>
    <StudentSandbox v-if="platform?.live" :key="editorGeneration" ref="studentSandbox" :pid="problem.id" :title="problem.title" :stack="problem.stack"
      :files="files" :upstream="upstream" :practice="!exam" :version="version" :frozen="frozen" :test="problem.commands.test"
      :running="running" :output="output" :execute="(cmd, signal) => run(cmd, true, signal)" />
    <el-dialog v-model="showSuggestion" title="确认应用 AI 建议" width="min(92vw, 980px)">
      <section v-for="(diff, index) in suggestionDiffs" :key="index" class="suggestion-diff">
        <strong>{{ diff.path }}</strong>
        <div class="diff-pair">
          <div>
            <span>修改前 · 第 {{ diff.oldStart }} 行</span>
            <pre>{{ diff.oldText ?? "（空文件）" }}</pre>
          </div>
          <div>
            <span>修改后 · 第 {{ diff.newStart }} 行</span>
            <pre>{{ diff.newText || "（空文件）" }}</pre>
          </div>
        </div>
      </section>
      <template #footer
        ><el-button @click="showSuggestion = false">取消</el-button
        ><el-button
          type="primary"
          :disabled="frozen"
          @click="applySuggestions"
          >{{ suggestions.length === 1 ? '应用到 ' + suggestions[0].path : '应用到 ' + suggestions.length + ' 个文件' }}</el-button
        ></template
      ></el-dialog
    >
  </template>
</template>
<style scoped>
.pane-switcher { display: none; }
.results-panel.collapsed { height: auto; }
.results-panel.collapsed > :not(.work-tabs) { display: none; }
.work-tabs .results-toggle { margin-left: auto; padding: 0 6px; }
.results-toggle[aria-expanded="false"] svg { transform: rotate(180deg); }
.work-toolbar > div:first-child { flex: 1; flex-wrap: nowrap; }
.work-toolbar > div:first-child b { min-width: 0; text-overflow: ellipsis; white-space: nowrap; overflow: hidden; }
.work-toolbar .el-select, .work-toolbar .tag { flex: none; }
.editor-status .text-link { color: var(--accent); font-size: 12px; }
@media (max-width: 760px) {
  .work-toolbar { padding: 8px 12px; gap: 6px; }
  .work-toolbar > div:first-child { flex: 1 1 100%; }
  .work-toolbar > div:last-child { gap: 6px; }
  .work-toolbar .el-button { height: 34px; padding-inline: 9px; }
  .work-toolbar .countdown { font-variant-numeric: tabular-nums; }
  .pane-switcher {
    flex: none;
    display: flex;
    padding: 5px 10px;
    background: var(--surface);
    border-bottom: 1px solid var(--line);
  }
  .pane-switcher button {
    flex: 1;
    padding: 9px 0;
    font-size: 13px;
    border: 0;
    border-radius: 8px;
    color: var(--muted);
    background: transparent;
  }
  .pane-switcher [aria-pressed="true"] { background: var(--tint); color: var(--accent); font-weight: 600; }
  .workbench-grid:not([data-pane="statement"]) > .work-statement,
  .workbench-grid:not([data-pane="editor"]) > .work-code,
  .workbench-grid:not([data-pane="assistant"]) > .work-ai { display: none; }
  .work-statement, .work-code, .work-ai { flex: 1; min-height: 0; height: auto; max-height: none; }
  .work-code { overflow-y: auto; }
  .project-editor-layout { min-height: 320px; overflow-y: auto; }
  .project-editor-main { overflow-y: auto; }
  .project-editor-main .results-panel:not(.collapsed) { height: clamp(152px, 26dvh, 220px); }
  .work-tabs { gap: 14px; overflow-x: auto; padding: 0 12px; }
  .work-toolbar :deep(.el-select__selected-item) { font-size: 12px; }
  .work-tabs > button { flex: none; }
  .work-notice, .resume-strip { overflow-y: auto; max-height: 25dvh; }
}
@media (max-width: 480px) {
  .work-toolbar .tag { display: none; }
  .work-toolbar .el-button { padding: 0 7px; font-size: 12px; }
  .work-toolbar .el-button :deep(svg) { display: none; }
  .work-toolbar > div:last-child { gap: 4px; }
}

.suggestion-diff { margin-bottom: 14px; overflow-wrap: anywhere; }
.diff-pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 8px; margin-top: 6px; }
.diff-pair > div { min-width: 0; padding: 10px; border-radius: 6px; background: #fff1f0; color: #892623; }
.diff-pair > div + div { background: #eaf8ef; color: #185c38; }
.diff-pair span { font-size: 12px; }
.diff-pair pre { margin: 6px 0 0; max-height: 50vh; overflow: auto; white-space: pre-wrap; tab-size: 4; line-height: 1.5; }

.resume-strip {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 9px 20px;
  background: #f1f6ff;
  border-bottom: 1px solid #dce7fc;
  color: #254d9f;
  font-size: 13px;
}
.resume-strip > span, .resume-strip > div { display: flex; align-items: center; gap: 8px; }
.resume-strip time { font-size: 12px; color: #566c90; }
.restart-summary { line-height: 1.7; }
.restart-cancel { margin-right: 8px; }
.restart-summary p { margin: 8px 0 0; }
@media (max-width: 540px) {
  .resume-strip { padding: 10px 12px; }
  .resume-strip time { display: none; }
}
.chat-message.assistant {
  min-width: 0;
  overflow-wrap: anywhere;
}
.chat-message > small {
  display: block;
  margin-bottom: 4px;
}
.chat-message .request-details { margin-top: 10px; font-size: 11px; }
.chat-input .stop-reply {
  display: inline-grid;
  place-items: center;
  width: 27px;
  height: 27px;
  padding: 0;
  border: 0;
  border-radius: 7px;
  color: white;
  background: #315bc5;
  cursor: pointer;
}
.stop-reply span { width: 9px; height: 9px; border-radius: 2px; background: currentColor; }
.stop-reply:focus-visible { outline: 2px solid #315bc5; outline-offset: 3px; }
</style>

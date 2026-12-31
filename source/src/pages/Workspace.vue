<script setup lang="ts">
import {
  ref,
  shallowRef,
  computed,
  watch,
  h,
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
import AssistantMark from "../components/AssistantMark.vue";
import ChatMarkdown from "../components/ChatMarkdown.vue";
import ReferenceSolution from "../components/ReferenceSolution.vue";
import ProblemDiscussions from "../components/ProblemDiscussions.vue";
import AgentActivity, { summarizeAgentActivity, type AgentActivityRecord } from "../components/AgentActivity.vue";
import ResizableWorkspace from "../components/ResizableWorkspace.vue";
import ProjectExplorer from "../components/ProjectFiles.vue";
import { state, userId } from "../store";
import { examNow, formatCountdown, secondsLeft } from "../examClock";
import { examOverviewPath, workspacePath } from "../workspaceWindow";
import { handInPaper } from "../examPaper";
import StudentSandbox from "../components/StudentSandbox.vue";
import { platform, type JobProgress, type WorkspaceInfo } from "../services/platform";
import { api, isMock, ApiError, request } from "../services/api";
import { aiStrengthLabels, canUseAI, formatTime, validatePackagePath } from "../domain";
import { downloadProject, sameFiles, upgradeDraft } from "../project";
import type { Draft, ProjectFiles } from "../types";
const CodeEditor = defineAsyncComponent({
  loader: () => import("../components/CodeEditor.vue"),
  delay: 0,
  loadingComponent: () => h("div", { class: "editor-loading", role: "status" }, "正在加载编辑器…"),
});
const route = useRoute(),
  router = useRouter();
const exam = computed(() => state.exams.find((e) => e.id === route.query.exam));
const problem = computed(() => {
  if (!exam.value) return state.problems.find(p => p.id === route.params.id);
  if (exam.value.participating === false) return;
  return exam.value.snapshots?.find(p => p.id === route.params.id);
});
const statementTabs = computed(() => {
  const tabs = ["项目任务", "验收标准", "评分量规"];
  if (problem.value?.hasSolution) tabs.push("参考题解");
  return tabs;
});
const shortTab: Record<string, string> = { 项目任务: "任务", 验收标准: "验收", 评分量规: "评分", 参考题解: "题解" };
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
const savedFiles = shallowRef(workspaceFiles(confirmed));
const filePaths = computed(() => Object.keys(files.value));
const resumeVisible = ref(!!(platform?.live && initial && problem.value &&
  (initial.explanation?.trim() || initial.aiHistory?.length || !sameFiles(files.value, problem.value.files))));
const restartDialog = ref(false), wholeExam = ref(false), restarting = ref(false);
const editorGeneration = ref(0);
const workspaceInfo = ref<WorkspaceInfo | null>(null);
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
const unsaved = { icon: "circle", text: "有未保存修改" };
const synchronized = { icon: "success", text: "已同步到服务器" };
const saveState = ref(pendingDraft ? { icon: "clock", text: "已恢复本地修改" }
  : initial ? synchronized : { icon: "circle", text: "尚未保存" });
const statement = ref<HTMLElement>();
const results = ref<HTMLElement>();
const explanation = ref(initial?.explanation || ""),
  version = ref(confirmed?.version || 0),
  file = ref(initial?.activeFile || problem.value?.entryFile || "README.md"),
  leftTab = ref("项目任务"),
  bottomTab = ref("项目检查"),
  panelOpen = ref(false),
  readOnly = ref(false),
  offline = ref(!navigator.onLine),
  conflict = ref(!!diverged),
  confirming = ref(false),
  operation = ref<"submit" | "handIn" | null>(null),
  busy = computed(() => operation.value !== null),
  running = ref(false),
  output = ref(""),
  runShown = ref(false),
  runFailed = ref(false),
  message = ref(""),
  aiBusy = ref(false),
  showSuggestion = ref(false),
  chat = ref<ChatMessage[]>([...(initial?.aiHistory || [])]),
  receipt = ref(exam.value?.receipt || "");
const mobileView = ref("代码");
const statementScroll = new Map<string, number>();
watch(leftTab, (tab, previous) => {
  statementScroll.set(previous, statement.value?.scrollTop || 0);
  nextTick(() => statement.value?.scrollTo(0, statementScroll.get(tab) || 0));
});
function openPanel(tab: string) {
  bottomTab.value = tab;
  panelOpen.value = true;
  results.value?.scrollTo(0, 0);
  if (tab === "草稿历史") void refreshHistory();
}
const waitingForReply = computed(() => aiBusy.value && chat.value.at(-1)?.role === "user");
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
const narrow = window.matchMedia("(max-width: 1179px)");
const explorerOpen = ref(!narrow.matches);
const openedFiles = ref([file.value]);
const tabs = ref<HTMLElement>();
watch(file, (path) => {
  if (!openedFiles.value.includes(path)) openedFiles.value.push(path);
  nextTick(() => {
    const list = tabs.value;
    const active = list?.querySelector<HTMLElement>(".active");
    if (!list || !active) return;
    const { left, right } = active.getBoundingClientRect();
    const rect = list.getBoundingClientRect();
    if (left < rect.left) list.scrollLeft += left - rect.left;
    else if (right > rect.right) list.scrollLeft += right - rect.right;
  });
});
function closeMobileExplorer() {
  if (narrow.matches) explorerOpen.value = false;
}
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
const baseNow = () => examNow(exam.value?.id);
const now = ref(baseNow());
const remaining = computed(() => exam.value ? secondsLeft(exam.value.end, now.value) : 0);
const timeText = computed(() => formatCountdown(remaining.value));
const frozen = computed(
  () =>
    confirming.value || restarting.value || conflict.value || readOnly.value || !!receipt.value || (!!exam.value && remaining.value <= 0),
);
const changingDraft = computed(() => frozen.value || offline.value || aiBusy.value || busy.value || running.value);
const questionIndex = computed(() => exam.value?.problemIds.indexOf(String(route.params.id)) ?? -1);
const switching = ref(false);
const switchDisabled = computed(() => switching.value || busy.value || restarting.value);
async function switchQuestion(index: number) {
  const paper = exam.value;
  if (!paper || !paper.problemIds[index] || index === questionIndex.value || switchDisabled.value) return;
  switching.value = true;
  try {
    await router.replace(workspacePath(paper.problemIds[index], paper.id));
  } finally {
    switching.value = false;
  }
}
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
    closeMobileExplorer();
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
const modelLabel = computed(() => usage.value.model || exam.value?.model || workspaceInfo.value?.model ||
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
    if (offline.value) saveState.value = { icon: "save", text: "已保存到本地" };
  } catch {
    saveState.value = { icon: "warning", text: "本地空间不足，请下载草稿" };
  }
}
async function saveDraft(): Promise<boolean> {
  const sent = revision;
  const outgoing = snapshot();
  saveState.value = { icon: "refresh", text: "保存中…" };
  try {
    const result = await api.saveDraft(key, outgoing);
    version.value = result.version;
    synced = sent;
    savedFiles.value = outgoing.files;
    if (revision === sent) {
      draftStore.removeItem(unsyncedKey);
      saveState.value = isMock ? { icon: "success", text: "已保存" } : synchronized;
    } else {
      keepLocal();
      saveState.value = unsaved;
    }
    return true;
  } catch (e) {
    saveState.value = { icon: "warning", text: (e as Error).message };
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
  saveState.value = unsaved;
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
  if (!platform?.live) return;
  try { historyRows.value = await platform.versions(key); }
  catch (e) { ElMessage.error((e as Error).message); }
}
function loadDraft(draft: Draft, status: string) {
  files.value = workspaceFiles(draft);
  savedFiles.value = draft.files;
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
  saveState.value = { icon: "success", text: status };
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
    bottomTab.value = "项目检查";
    panelOpen.value = false;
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
  if (!inSandbox) {
    mobileView.value = "代码";
    openPanel("项目检查");
  }
  runTask.value = null;
  runFailed.value = false;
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
      runFailed.value = task.status === "code_error";
      if (signal?.aborted) cancel();
    };
    if (platform?.live && upstream.value) r = await platform.fullCheck(problem.value.id, files.value, update);
    else if (platform?.live) r = await platform.runCommand(problem.value.id, files.value, command, update);
    else r = await api.run(problem.value.id, files.value);
    output.value = r.message;
    runShown.value = true;
  } catch (e) {
    runFailed.value = true;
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
  operation.value = "submit";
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
      ElMessage.success("本题已提交。交卷前仍可修改，最终以交卷时的已保存内容为准。");
    } else router.push("/reports/" + s.id);
  } catch (e) {
    if (problem.value.requiresHumanReview && (e as Error).message.includes("验证说明")) {
      mobileView.value = "代码";
      openPanel("验证说明");
    }
    ElMessage.error((e as Error).message);
  } finally {
    operation.value = null;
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
  operation.value = "handIn";
  try {
    if (!auto) {
      if (!await saveCurrent()) return ElMessage.warning("请先同步草稿再交卷");
      confirming.value = true;
    }
    const sheet = await handInPaper(paper, auto, () => {
      mobileView.value = "代码";
      openPanel("验证说明");
    });
    if (!sheet) return;
    receipt.value = sheet.receipt;
    ElMessage.success(auto ? "考试已结束，已自动交卷" : "交卷成功");
  } catch (e) {
    if (!auto) ElMessage.error((e as Error).message);
    else saveState.value = { icon: "clock", text: "正在确认交卷结果" };
  } finally {
    confirming.value = false;
    operation.value = null;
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
  if (exam.value) {
    const path = examOverviewPath(exam.value.id);
    if (history.state?.back === path) router.back();
    else await router.replace(path);
    return;
  }
  if (window.name.startsWith("codelab-workspace-") && window.opener && !window.opener.closed) {
    if (await beforeChange() === false) return;
    window.opener.focus();
    window.close();
  } else {
    await router.push("/problems");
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
  narrow.addEventListener("change", closeMobileExplorer);
  window.addEventListener("pagehide", releasePracticeLock);
  if (platform?.live && problem.value) {
    platform.workspace(scope, problem.value.id).then(info => { workspaceInfo.value = info; })
      .catch(e => ElMessage.error(e.message));
  }
  periodicSave = setInterval(() => { if (revision !== synced && !offline.value) void save(); }, 15000);
  heartbeat = setInterval(acquire, 3000);
  tick = setInterval(() => {
    now.value = baseNow();
    if (exam.value && remaining.value === 0 && !receipt.value) handIn(true);
  }, 1000);
  window.addEventListener("online", online);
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
    saveState.value = synchronized;
  }
  if (problem.value && !frozen.value && !conflict.value) void save();
});
onBeforeUnmount(() => {
  narrow.removeEventListener("change", closeMobileExplorer);
  clearTimeout(localTimer);
  clearInterval(periodicSave);
  clearInterval(tick);
  clearInterval(heartbeat);
  clearTimeout(saveTimer);
  window.removeEventListener("pagehide", releasePracticeLock);
  releasePracticeLock();
  window.removeEventListener("online", online);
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
        <button class="icon-btn" :class="{ 'paper-back': exam }" :disabled="!!exam && switchDisabled"
          :aria-label="exam ? '返回试卷总览' : '返回题库'" @click="returnToCourse">
          <Icon name="back" /><span v-if="exam">试卷总览</span>
        </button>
        <b :title="problem.title">{{ problem.title }}</b>
        <span class="tag blue">{{ receipt ? "只读答卷" : exam ? "考试模式" : "自由练习" }}</span>
        <nav v-if="exam && exam.problemIds.length > 1" class="question-nav" aria-label="考试题目">
          <button aria-label="上一题" title="上一题" :disabled="switchDisabled || questionIndex === 0"
            @click="switchQuestion(questionIndex - 1)">
            <Icon name="right" :size="17" /><span>上一题</span>
          </button>
          <strong aria-live="polite">{{ questionIndex + 1 }}/{{ exam.problemIds.length }}</strong>
          <button aria-label="下一题" title="下一题" :disabled="switchDisabled || questionIndex === exam.problemIds.length - 1"
            @click="switchQuestion(questionIndex + 1)">
            <span>下一题</span><Icon name="right" :size="17" />
          </button>
        </nav>
      </div>
      <div v-if="!receipt" class="project-actions">
        <el-button v-if="platform?.live" @click="studentSandbox?.openTerminal()"><Icon name="terminal" :size="15" />个人沙箱</el-button><el-button :loading="running" :disabled="frozen" @click="run()"
          ><Icon name="play" :size="15" />{{ upstream ? "完整验证" : "检查项目" }}</el-button
        ><el-button
          type="primary" :title="exam ? '提交当前题目，完成整份试卷后还需交卷' : '提交后查看本题报告'"
          :loading="operation === 'submit'"
          :disabled="frozen || busy"
          @click="submit"
          ><Icon name="send" :size="15" />提交项目</el-button>
      </div>
      <div v-if="exam && !receipt" class="exam-controls">
        <span class="countdown" role="timer" :class="{ urgent: remaining <= 300 }">
          <Icon name="clock" :size="16" />{{ timeText }}
        </span>
        <el-button
          type="primary"
          plain
          :disabled="frozen || busy || conflict || offline"
          :loading="operation === 'handIn' && !confirming"
          @click="handIn(false)"
          >交卷</el-button
        >
      </div>
    </div>
    <div v-if="offline || conflict || readOnly || receipt" class="work-notice" role="status" :class="{ complete: receipt }">
      <Icon :name="receipt ? 'success' : 'warning'" :size="16" />{{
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

    <div class="mobile-panes" role="group" aria-label="工作区视图">
      <button v-for="view in ['题目', '代码', 'AI']" :key="view"
        :aria-pressed="mobileView === view" @click="mobileView = view">{{ view }}</button>
    </div>
    <ResizableWorkspace :data-view="mobileView"
      ><template #statement>
        <section class="statement-pane">
          <div class="work-tabs" :class="{ extended: problem.hasSolution }">
            <button
              v-for="t in statementTabs"
              :key="t"
              :aria-label="t"
              :class="{ active: leftTab === t }"
              :aria-pressed="leftTab === t"
              @click="leftTab = t"
            >
              <span class="tab-name">{{ t }}</span><span class="tab-short">{{ shortTab[t] }}</span>
            </button>
          </div>
          <div ref="statement" class="work-statement">
            <div v-if="leftTab === '项目任务'" class="statement-body">
              <div class="inline-tags">
                <span class="tag blue">{{ problem.type }}</span
                ><span class="difficulty" :data-level="problem.difficulty">{{ problem.difficulty }}</span
                ><span v-for="label in projectTags" :key="label" class="tag gray">{{ label }}</span
                ><span class="muted tiny mono"
                  >{{ problem.id }} · {{ problem.version }}</span
                >
              </div>
              <h2>{{ problem.title }}</h2>
              <ProblemDiscussions v-if="!exam" :problem="problem.id" new-window />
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
            <ReferenceSolution v-else-if="leftTab === '参考题解'" class="statement-body"
              :problem="problem.id" :version="problem.version" :exam="exam?.id" />
            <RubricPanel v-else :weights="problem.weights" :verified="problem.verifiedTests" />
          </div>
        </section></template
      ><template #editor>
        <section class="work-code">
          <div class="editor-top">
            <button class="icon-btn" aria-label="切换文件资源管理器"
              :aria-pressed="explorerOpen" @click="explorerOpen = !explorerOpen">
              <Icon name="folder" :size="16" />
            </button>
            <div
              ref="tabs"
              class="editor-open-tabs"
              role="tablist"
              aria-label="已打开文件"
            >
              <div
                v-for="path in openedFiles"
                :key="path"
                class="editor-file-tab"
                :class="{ active: file === path, changed: files[path] !== problem.files[path], pending: files[path] !== savedFiles[path] }"
              >
                <button
                  role="tab"
                  :aria-selected="file === path"
                  :title="path + (files[path] !== savedFiles[path] ? ' · 未保存' : files[path] !== problem.files[path] ? ' · 已修改' : '')"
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
            <button class="text-link" @click="exportProject">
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
              @update:model-value="closeMobileExplorer"
              :repository="problem.repository"
              :read-only="frozen"
              @create="addFile"
            />
            <div class="project-editor-main">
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
                <span role="status" :class="'save-' + saveState.icon"
                  ><Icon :key="saveState.icon" :name="saveState.icon" :size="14" />{{ saveState.text }}</span
                ><span
                  >UTF-8 · v{{ version }}
                  <button class="text-link tiny" :disabled="frozen" @click="saveCurrent">
                    保存
                  </button></span
                >
              </div>
              <div ref="results" class="results-panel" :class="{ collapsed: !panelOpen }">
                <div class="work-tabs">
                  <button
                    v-for="t in platform?.live ? ['项目检查', '验证说明', '草稿历史'] : ['项目检查', '验证说明']"
                    :key="t"
                    :class="{ active: panelOpen && bottomTab === t }"
                    :aria-pressed="panelOpen && bottomTab === t"
                    @click="openPanel(t)"
                  >
                    {{ t }}
                  </button>
                  <button class="panel-toggle" :aria-expanded="panelOpen"
                    :aria-label="panelOpen ? '收起底部面板' : '展开底部面板'"
                    @click="panelOpen ? panelOpen = false : openPanel(bottomTab)">
                    <Icon name="down" :size="16" />
                  </button>
                </div>
                <div v-if="bottomTab === '项目检查'" class="run-output">
                  <div v-if="!runShown && !running" class="empty-console">
                    <Icon name="terminal" :size="25" /><span
                      >检查项目文件，查看测试命令</span
                    >
                  </div>
                  <p v-else-if="running" class="run-state" role="status">
                    <Icon name="refresh" :size="14" />{{ runTask?.status === "queued" ? "排队中…" : runTask ? "正在运行…" : "正在请求运行服务…" }}
                    <button v-if="runTask" class="text-link" @click="stopJob(runTask)">停止运行</button>
                  </p>
                  <template v-else>
                    <div class="run-state" role="status" :class="{ failed: runFailed }">
                      <Icon :name="runFailed ? 'warning' : 'success'" :size="15" />
                      {{ runTask?.status === "cancelled" ? "已停止" : runFailed ? "检查未通过" : "检查完成" }}
                    </div>
                    <pre>{{ output }}</pre>
                  </template>
                </div>
                <div v-else-if="bottomTab === '草稿历史'" class="run-output">
                  <button v-if="!frozen && !resumeVisible" class="text-link" :disabled="changingDraft"
                    @click="openRestart"><Icon name="refresh" :size="13" />从头开始</button>
                  <p v-if="!historyRows.length">暂无已保存的版本</p>
                  <p v-for="row in historyRows" :key="row.version"><span class="mono">v{{ row.version }}</span> · {{ new Date(row.updatedAt).toLocaleTimeString() }}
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
            <AssistantMark :activity="visibleChat.at(-1)?.activity" />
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
              <AssistantMark class="assistant-art" />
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
              aria-label="向 AI 助手提问"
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
    <StudentSandbox v-if="platform?.live" :key="editorGeneration" ref="studentSandbox" :pid="problem.id" :title="problem.title" :info="workspaceInfo"
      :files="files" :upstream="upstream" :practice="!exam" :version="version" :frozen="frozen" :test="problem.commands.test"
      :running="running" :output="output" :execute="(cmd, signal) => run(cmd, true, signal)" />
    <el-dialog v-model="showSuggestion" title="确认应用 AI 建议" width="min(92vw, 980px)">
      <section v-for="(diff, index) in suggestionDiffs" :key="index" class="suggestion-diff">
        <strong>{{ diff.path }}</strong>
        <div class="diff-pair">
          <div v-for="(lines, side) in [diff.oldLines, diff.newLines]" :key="side">
            <strong>{{ side ? "修改后" : "修改前" }}</strong>
            <pre><span v-for="(line, row) in lines" :key="row" :class="{ changed: line?.changed, blank: !line }"><i aria-hidden="true">{{ line?.number }} {{ line?.changed ? (side ? '+' : '−') : ' ' }}</i>{{ line?.text }}</span></pre>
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
.mobile-panes { display: none; }
.work-toolbar > div:first-child { flex: 1; }
.work-toolbar > div > b { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.work-toolbar .exam-controls { border-left: 1px solid var(--line); padding-left: 16px; }
.work-toolbar .icon-btn { flex-shrink: 0; }
.question-nav {
  display: flex; flex: none; align-items: center; margin-left: auto; gap: 3px;
  background: var(--ice); border-radius: 9px; font-variant-numeric: tabular-nums;
}
.question-nav button {
  border: 0; border-radius: 8px; height: 34px; min-width: 36px; padding: 0 10px;
  gap: 3px; font-size: 13px; font-weight: 500; background: transparent; color: var(--ink);
}
.question-nav button:first-child svg { transform: rotate(180deg); }
.question-nav button:enabled:hover { color: var(--blue); background: #e6edff; }
.question-nav button:disabled { color: var(--secondary); }
.work-toolbar .paper-back { font-size: 13px; font-weight: 600; height: 34px; padding-inline: 10px; }
.question-nav strong { color: var(--blue); font-size: 14px; text-align: center; min-width: 50px; }
.work-code .editor-top { padding: 0 10px 0 4px; gap: 6px; background: var(--ice); }
.work-code .editor-top .icon-btn { width: 36px; height: 100%; flex: none; }
.editor-top .text-link { flex: none; font-size: 13px; height: 100%; }
.editor-top .editor-open-tabs { flex: 1; height: 100%; border: none; border-left: 1px solid var(--line); scrollbar-width: thin; }
.project-editor-main .results-panel.collapsed { height: auto; overflow: hidden; }
.results-panel.collapsed > :not(.work-tabs) { display: none; }
.results-panel .panel-toggle { width: 36px; display: grid; place-items: center; margin-left: auto; padding: 0; }
.collapsed .panel-toggle svg { transform: rotate(180deg); }
.countdown.urgent { color: #ac351a; background: #fff0e9; }
.work-notice.complete { color: #137354; background: #e8faf4; }
.work-statement, .chat-body, .results-panel { overflow-anchor: none; overscroll-behavior: contain; }
.statement-pane { container-type: inline-size; }
.tab-short { display: none; }
.statement-pane .work-tabs.extended { justify-content: space-between; gap: 6px; padding-inline: 14px; }
@container (max-width: 295px) {
  .statement-pane .work-tabs.extended { padding-inline: 8px; }
  .statement-pane .extended > button { font-size: 12px; }
}
@container (max-width: 245px) {
  .tab-name { display: none; }
  .tab-short { display: inline; }
  .statement-pane .work-tabs > button { flex: 1; }
}
.statement-body { line-height: 1.85; overflow-wrap: anywhere; }
.statement-body h2 { line-height: 1.45; color: var(--ink); text-wrap: balance; }
.statement-body li + li { margin-top: 7px; }
.statement-body li::marker { color: var(--blue); font-weight: 600; }
.editor-file-tab:is(.changed, .pending) [role="tab"]::after {
  content: ""; width: 6px; height: 6px; border-radius: 50%; background: #2a72cf;
}
.editor-file-tab.pending [role="tab"]::after { background: var(--amber); }
.run-state { display: flex; align-items: center; gap: 7px; color: #117556; font-weight: 600; }
.run-state.failed { color: #b03740; }
div.run-state > svg { animation: reveal .2s var(--ease-out); }
p.run-state { margin: 0; color: var(--blue); }
p.run-state > svg { animation: spin 1.2s linear infinite; }
.run-state button { margin-left: auto; }
@media (max-width: 1179px) {
  .project-editor-layout {
    position: relative;
    grid-template-columns: minmax(0, 1fr);
  }
  .project-editor-layout .project-explorer {
    position: absolute;
    inset: 0 auto 0 0;
    width: min(275px, 80%);
    z-index: 6;
    box-shadow: 6px 0 20px #193f9924;
  }
  .work-toolbar:has(.countdown) .tag { display: none; }
  .question-nav button { padding: 0 6px; font-size: 12px; white-space: nowrap; }
  .question-nav button svg { display: none; }
}
@media (max-width: 960px) {
  .statement-pane, .work-code, .work-ai {
    position: absolute;
    inset: 0;
    border: 0;
    visibility: hidden;
  }
  [data-view="题目"] .statement-pane,
  [data-view="代码"] .work-code,
  [data-view="AI"] .work-ai { visibility: visible; }
  .project-editor-main .results-panel { height: clamp(100px, 24dvh, 185px); }
  .project-editor-main { overflow: auto; }
  .mobile-panes {
    display: flex; background: #eff4fb; padding: 4px; flex: none;
    border-bottom: 1px solid var(--line);
  }
  .mobile-panes button {
    flex: 1; height: 36px; background: transparent; color: var(--secondary);
    font-size: 14px; border: none; border-radius: 8px; transition: background .15s, color .15s;
  }
  .mobile-panes button[aria-pressed="true"] {
    color: var(--blue); background: white; box-shadow: 0 2px 6px #1d3e7114; font-weight: 600;
  }
  .work-toolbar { padding: 6px 10px; gap: 5px; }
  .work-toolbar > div { gap: 5px; }
  .work-toolbar > div > b { flex: 1; }
  .work-toolbar :deep(.el-button) { padding-inline: 7px; margin: 0; flex: auto; }
  .work-toolbar .countdown { font-size: 13px; padding: 5px; margin: 0; }
  .work-toolbar .exam-controls { padding-left: 5px; }
  .work-tabs { justify-content: space-around; min-height: 39px; padding: 0 10px; }
  .results-panel .work-tabs > :not(.panel-toggle) { flex: 1; }
  .chat-body { padding: 14px; }
  .work-ai { overflow-y: auto; }
  .work-ai .chat-body { min-height: 100px; }
}
@media (max-width: 820px) {
  .work-toolbar .project-actions { order: 1; flex-basis: 100%; }
  .work-toolbar .exam-controls { border: none; padding-left: 0; }
}
@media (max-width: 560px) {
  .work-toolbar:has(.question-nav) b { display: none; }
  .work-toolbar .paper-back { font-size: 12px; padding-inline: 6px; gap: 3px; }
  .question-nav { flex: 1; justify-content: space-between; gap: 0; }
  .question-nav button { padding: 0 3px; }
  .question-nav strong { font-size: 12px; min-width: 36px; }
}
@media (max-width: 410px) {
  .question-nav button { padding: 0; min-width: 32px; }
  .question-nav button svg { display: block; }
  .question-nav button span { display: none; }
}
@media (max-width: 380px) {
  .work-toolbar :deep(.el-button:not(.is-loading) svg) { display: none; }
  .work-toolbar:has(.question-nav) { padding-inline: 6px; }
  .work-toolbar:has(.question-nav) .countdown svg { display: none; }
}
@media (max-width: 960px) and (max-height: 580px) {
  .workbench-grid { min-height: 300px; }
  .project-editor-main .monaco-host { min-height: 125px; }
}
.suggestion-diff { margin-bottom: 14px; overflow-wrap: anywhere; }
.suggestion-diff > strong { font: 600 13px var(--mono); color: var(--ink); }
.diff-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; margin-top: 8px; }
.diff-pair > div { --tint: #ffeaed; --tone: #a03246; background: var(--ice); border-radius: 9px; overflow: hidden; }
.diff-pair > div + div { --tint: #dcfaf1; --tone: #096551; }
.diff-pair strong { display: block; padding: 8px 12px; color: var(--tone); font-size: 13px; background: var(--tint); }
.diff-pair pre { margin: 0; padding-block: 8px; white-space: pre-wrap; tab-size: 4; line-height: 1.65; font-size: 12px; }
.diff-pair span { display: block; padding: 0 8px 0 8ch; min-height: 1.65em; }
.diff-pair i { display: inline-block; width: 7ch; margin: 0 1ch 0 -8ch; text-align: right; color: #64758d; font-style: normal; user-select: none; }
.diff-pair .changed { background: var(--tint); color: var(--tone); }
.diff-pair .changed i { color: inherit; font-weight: 600; }
@media (max-width: 760px) {
  .diff-pair { grid-template-columns: minmax(0, 1fr); }
  .diff-pair .blank { display: none; }
}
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
.chat-message .request-details { margin-top: 10px; font-size: 12px; }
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

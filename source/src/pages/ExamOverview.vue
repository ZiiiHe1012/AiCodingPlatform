<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import Icon from "../components/Icon.vue";
import LoadState from "../components/LoadState.vue";
import PageHeading from "../components/PageHeading.vue";
import { examNow, formatCountdown, secondsLeft } from "../examClock";
import { handInPaper, paperResults, type AnswerState } from "../examPaper";
import { useListView } from "../listView";
import { isMock } from "../services/api";
import { backend } from "../services/contracts";
import { errorText, showError } from "../services/management";
import { platform } from "../services/platform";
import { state } from "../store";
import { workspacePath } from "../workspaceWindow";

const route = useRoute(), router = useRouter();
const id = String(route.params.examId);
const paper = state.exams.find(e => e.id === id && e.participating !== false && e.problemIds.length);
const answers = ref<Record<string, AnswerState>>({});
const total = ref<number>();
const ready = ref(false), loading = ref(false), loadError = ref(""), submitting = ref(false);
const now = ref(examNow(id));
const remaining = computed(() => paper ? secondsLeft(paper.end, now.value) : 0);
const graded = computed(() => !!paper?.receipt && paper.published);
const rows = computed(() => paper?.problemIds.map((pid, i) => {
  const answer = answers.value[pid] || { answered: false };
  return { pid, problem: paper.snapshots?.find(p => p.id === pid), weight: paper.weights[i], answer, status: statusOf(answer) };
}) || []);
const count = computed(() => rows.value.filter(r => r.answer.answered).length);
useListView("paper", {}, ready, id);

function statusOf(a: AnswerState) {
  if (!a.answered) return { text: "未作答", icon: "circle" };
  if (a.missing?.length) return { text: "待补说明", icon: "warning" };
  if (!graded.value) return { text: "已作答", icon: "success" };
  if (a.points != null) return { text: "已评分", icon: "success" };
  if (["PENDING_REVIEW", "SYSTEM_FAILED"].includes(a.submission?.status || ""))
    return { text: "待复核", icon: "warning" };
  return { text: "评分中", icon: "clock", pending: true };
}
let disposed = false;
let timer: ReturnType<typeof setInterval>;
let poll: ReturnType<typeof setTimeout>;
async function refresh(reload = false) {
  if (!paper || loading.value) return;
  clearTimeout(poll);
  loading.value = true;
  loadError.value = "";
  try {
    if (reload && !isMock) Object.assign(paper, await backend.exams.detail(id));
    const result = await paperResults(paper);
    answers.value = result.answers;
    total.value = result.total;
    ready.value = true;
    if (!disposed && !isMock && rows.value.some(r => r.status.pending))
      poll = setTimeout(() => refresh(), 4000);
  } catch (e) {
    loadError.value = errorText(e);
  } finally { loading.value = false; }
}
async function submit(auto = false) {
  if (!paper || paper.receipt || submitting.value || platform?.examReadOnly) return;
  submitting.value = true;
  try {
    const sheet = await handInPaper(paper, auto);
    if (!sheet) return;
    paper.receipt = sheet.receipt;
    ElMessage.success(auto ? "考试已结束，已自动交卷" : "交卷成功");
    await refresh(true);
  } catch (e) {
    showError(e);
    await refresh(true);
  } finally { submitting.value = false; }
}
async function resume(event: Event) {
  if (event.type === "online" && !paper?.receipt && platform?.live) {
    try { await platform.renewSession(); }
    catch (e) { loadError.value = errorText(e); return; }
  }
  if (!submitting.value && !disposed) void refresh(true);
}
function back() {
  if (window.name.startsWith("codelab-workspace-") && window.opener && !window.opener.closed) {
    window.opener.focus();
    window.close();
  } else router.push("/exams/" + encodeURIComponent(id));
}
onMounted(() => {
  if (!paper) return;
  void refresh();
  timer = setInterval(() => {
    if (paper.receipt) return;
    now.value = examNow(id);
    if (!remaining.value && !submitting.value && !loadError.value) {
      if (isMock) void submit(true);
      else void refresh(true); // The server collects the saved answers at the deadline.
    }
  }, 1000);
  window.addEventListener("focus", resume);
  window.addEventListener("online", resume);
});
onBeforeUnmount(() => {
  disposed = true;
  clearInterval(timer);
  clearTimeout(poll);
  window.removeEventListener("focus", resume);
  window.removeEventListener("online", resume);
});
</script>

<template>
  <el-empty v-if="!paper" description="试卷尚未开放或无权访问">
    <el-button @click="back">返回考试详情</el-button>
  </el-empty>
  <div v-else class="paper-overview">
    <header class="overview-bar">
      <span class="brand"><img class="brand-mark" src="/codelab.svg" alt="" />CodeLab</span>
      <button class="text-link" :disabled="submitting" @click="back"><Icon name="back" :size="16" />考试详情</button>
      <template v-if="!paper.receipt">
        <span class="countdown" role="timer" :class="{ urgent: remaining <= 300 }">
          <Icon name="clock" :size="16" /><span>剩余时间</span>{{ formatCountdown(remaining) }}
        </span>
        <el-button type="primary" :loading="submitting" :disabled="loading || !!loadError || !remaining || platform?.examReadOnly"
          @click="submit()">交卷</el-button>
      </template>
      <span v-else class="positive">
        <Icon name="success" />{{ !graded ? "已交卷 · 等待成绩公布" : total == null ? "已交卷 · 等待评分" : "成绩已发布" }}
      </span>
    </header>
    <PageHeading :scene="graded ? 'chart' : 'calendar'">
      <div class="paper-title">
        <h1>{{ paper.title }}</h1>
        <div class="paper-meta">
          <span>{{ paper.className }}</span><span>共 {{ rows.length }} 题</span><span>满分 100 分</span>
        </div>
      </div>
    </PageHeading>
    <LoadState v-if="!ready || loadError" :error="loadError" @retry="refresh(true)" />
    <template v-else>
      <div class="overview-heading">
        <h2>试卷总览</h2>
        <span v-if="platform?.examReadOnly && !paper.receipt" class="tag orange">另一窗口正在作答 · 只读</span>
        <div v-if="graded" class="paper-total">总分 <strong>{{ total?.toFixed(2) ?? "—" }}</strong> / 100</div>
        <div v-else class="paper-progress">
          已作答 <strong>{{ count }} / {{ rows.length }}</strong>
          <el-progress :percentage="Math.round(count * 100 / rows.length)" :show-text="false" />
        </div>
      </div>
      <ol aria-label="考试题目" class="paper-questions" :class="{ graded }">
        <li v-for="({ pid, problem, weight, answer, status }, i) in rows" :key="pid">
          <button class="paper-question" :disabled="submitting || (!paper.receipt && !remaining)"
            @click="router.push(workspacePath(pid, id))">
            <span class="number">{{ String(i + 1).padStart(2, "0") }}</span>
            <span class="question-info">
              <strong>{{ problem?.title || pid }}</strong>
              <span v-if="!paper.receipt && paper.resumeProblemId === pid" class="tag blue">上次作答</span>
              <span v-if="problem" class="question-meta">
                <span class="difficulty" :data-level="problem.difficulty">{{ problem.difficulty }}</span>
                <span>{{ problem.type }}</span><span>{{ problem.stack }}</span>
              </span>
            </span>
            <span class="question-state" :class="status.icon">
              <Icon :name="status.icon" :size="16" />{{ status.text }}
            </span>
            <span class="points">
              <template v-if="graded"><strong>{{ answer.answered ? answer.points?.toFixed(2) ?? "—" : "0" }}</strong> / </template>
              {{ weight }} 分
            </span>
            <span class="open-question">
              <template v-if="paper.receipt || platform?.examReadOnly">{{ answer.answered ? "查看答卷" : "查看题目" }}</template>
              <template v-else>{{ answer.answered ? "继续作答" : "开始作答" }}</template>
              <Icon name="arrow" :size="16" />
            </span>
          </button>
          <RouterLink v-if="graded && answer.submission" class="text-link" :aria-label="'查看报告 · 第 ' + (i + 1) + ' 题'"
            :to="{ path: '/reports/' + answer.submission.id, query: { paper: id } }">
            <Icon name="chart" :size="16" />查看报告
          </RouterLink>
        </li>
      </ol>
      <p v-if="paper.receipt" class="receipt">交卷回执 <code>{{ paper.receipt }}</code></p>
      <p v-else-if="!platform?.examReadOnly" class="receipt">「提交项目」只提交当前题。完成整卷后请点「交卷」，以各题最后保存的内容为准。</p>
    </template>
  </div>
</template>

<style scoped>
.paper-overview {
  --page-inset: max(32px, (100vw - 1080px) / 2);
  flex: 1 0 auto; padding: 0 var(--page-inset) 40px; background: white; color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.overview-bar {
  display: flex; align-items: center; gap: 20px; position: sticky; top: 0; z-index: 3; background: white;
  margin: 0 calc(-1 * var(--page-inset)); padding: 12px var(--page-inset); border-bottom: 1px solid var(--line);
}
.overview-bar .brand { padding: 0 20px 0 0; gap: 8px; border-right: 1px solid var(--line); font-size: 21px; }
.brand-mark { width: 32px; height: 32px; }
.overview-bar .text-link { color: var(--secondary); margin-right: auto; min-height: 35px; }
.overview-bar .text-link:hover { color: var(--blue); }
.overview-bar .el-button { padding: 0 25px; }
.overview-bar .positive { display: flex; align-items: center; gap: 6px; font-weight: 600; }
.countdown { gap: 8px; padding-inline: 12px; }
.countdown span { font: 500 13px sans-serif; }
.countdown.urgent { color: #ac351a; background: #fff0e9; }
.paper-overview :deep(.section-heading) { margin-bottom: 0; padding-right: calc(var(--page-inset) + 300px); }
.paper-overview :deep(.heading-art) { right: calc(var(--page-inset) - 48px); }
.paper-meta, .question-meta { color: var(--secondary); display: flex; align-items: center; flex-wrap: wrap; gap: 5px 16px; }
.paper-meta { margin-top: 12px; overflow-wrap: anywhere; }
.paper-meta span + span { border-left: 1px solid #c9d6eb; padding-left: 16px; }
.overview-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; padding: 30px 0 18px; }
.overview-heading h2 { margin: 0 auto 0 0; font-size: 21px; }
.paper-progress, .paper-total { display: flex; align-items: center; gap: 8px; color: var(--secondary); }
.paper-progress strong { color: var(--ink); font-size: 15px; }
.paper-progress .el-progress { width: 140px; margin-left: 6px; }
.paper-total strong { font-size: 30px; line-height: 1; color: var(--blue); }
.paper-questions { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--line); }
.paper-questions li { display: flex; align-items: center; border-bottom: 1px solid var(--line); }
.paper-questions.graded li { display: grid; grid-template-columns: minmax(0, 1fr) 104px; }
.paper-questions .text-link { justify-self: center; padding: 12px 8px; white-space: nowrap; }
.graded .open-question { color: var(--secondary); }
.paper-questions .paper-question {
  flex: 1; display: grid; grid-template-columns: 46px minmax(0, 1fr) 100px 120px 100px; gap: 18px;
  align-items: center; min-width: 0; padding: 22px 14px; border-radius: 12px; border: none;
  text-align: left; background: none; overflow-wrap: anywhere; scroll-margin-top: 76px;
}
.number {
  width: 44px; height: 44px; display: grid; place-items: center; color: var(--blue); background: #eef3ff;
  font: 600 18px var(--mono); border-radius: 13px; transition: background .16s, color .16s;
}
.question-info strong { font-size: 17px; line-height: 1.55; font-weight: 600; }
.question-info .tag { vertical-align: 2px; margin-left: 10px; }
.question-meta { margin-top: 6px; font-size: 13px; }
.question-state, .open-question { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
.question-state { color: var(--secondary); font-size: 13px; }
.question-state.success { color: var(--el-color-success); }
.question-state.warning { color: var(--el-color-warning); }
.points { text-align: right; font-weight: 500; white-space: nowrap; }
.points strong { color: var(--blue); font-size: 17px; }
.open-question { color: var(--blue); justify-self: end; font-weight: 500; }
.open-question svg { transition: transform .18s var(--ease-out); }
.paper-question:is(:hover, :focus-visible) { background: var(--ice); }
.paper-question:is(:hover, :focus-visible) .number { background: var(--blue); color: white; }
.paper-question:is(:hover, :focus-visible) .open-question svg { transform: translateX(3px); }
.paper-question:active:enabled { transform: scale(.995); }
.receipt { color: var(--secondary); text-align: right; font-size: 13px; margin-top: 18px; overflow-wrap: anywhere; }
@media (max-width: 960px) {
  .paper-questions .paper-question { grid-template-columns: 40px minmax(0, 1fr) 84px 100px 86px; gap: 12px; padding-inline: 4px; }
  .number { width: 38px; height: 38px; font-size: 16px; }
  .question-info strong { font-size: 16px; }
}
@media (max-width: 760px) {
  .paper-overview { --page-inset: 18px; }
  .paper-overview :deep(.section-heading) { padding-right: var(--page-inset); }
  .paper-overview :deep(.heading-art) { right: -14px; }
  .paper-overview .paper-title { padding-right: min(28%, 144px); }
  .paper-title h1 { font-size: clamp(18px, 5.1vw, 22px); }
  .overview-bar { gap: 10px; padding-block: 8px; }
  .overview-bar .brand, .countdown span { display: none; }
  .overview-bar .el-button { padding-inline: 15px; }
  .countdown { gap: 5px; padding-inline: 7px; font-size: 14px; }
  .paper-meta, .question-meta { gap: 5px 10px; font-size: 12px; }
  .paper-meta span + span { padding-left: 0; border: none; }
  .overview-heading { padding: 20px 0 14px; }
  .overview-heading h2 { font-size: 18px; }
  .paper-total strong { font-size: 23px; }
  .paper-progress .el-progress { width: 14vw; margin-left: 0; }
  .paper-questions li, .paper-questions.graded li { display: block; position: relative; }
  .paper-questions .paper-question {
    width: 100%; grid-template-columns: 32px 1fr auto; gap: 10px; padding: 16px 0;
    grid-template-areas: "number info info" "number state points" "number action action";
  }
  .number { grid-area: number; align-self: start; border-radius: 10px; width: 32px; height: 32px; font-size: 14px; }
  .question-info { grid-area: info; }
  .question-meta { margin-top: 4px; }
  .question-state { grid-area: state; }
  .points { grid-area: points; font-size: 13px; }
  .open-question { grid-area: action; font-size: 13px; }
  .paper-questions:not(.graded) .paper-question {
    grid-template-columns: 32px 1fr auto auto; grid-template-areas: "number info info info" "number state points action";
  }
  .graded .open-question { justify-self: start; }
  .paper-questions .text-link { position: absolute; right: 0; bottom: 4px; padding-inline: 10px 0; font-size: 13px; }
}
</style>

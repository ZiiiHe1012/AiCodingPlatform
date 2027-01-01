<script setup lang="ts">
import PageHeading from "../components/PageHeading.vue";
import { ref, computed, watch, onMounted, onBeforeUnmount } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { downloadProject } from "../project";
import { examOverviewPath, workspacePath } from "../workspaceWindow";
import GradeEvidence from "../components/GradeEvidence.vue";
import ReferenceSolution from "../components/ReferenceSolution.vue";
import ProblemDiscussions from "../components/ProblemDiscussions.vue";
import Icon from "../components/Icon.vue";
import { state, userId } from "../store";
import type { Submission } from "../types";
import {
  dimensionNames,
  defaultWeights,
  weightedScore,
  formatTime,
} from "../domain";
import { platform } from "../services/platform";
import { api, isMock } from "../services/api";
import type { AssessmentReport } from "../services/contracts";
const route = useRoute(),
  router = useRouter();
const historyList = ref<HTMLElement>();
const history = computed(() => state.submissions.filter(s => s.userId === userId() || state.role !== "student"));
function submissionTitle(s: Submission) {
  return s.problemSnapshot?.title || state.problems.find(p => p.id === s.problemId)?.title || s.problemId;
}
function submissionTime(s: Submission) {
  return (s.kind === "final" ? "答卷" : s.kind === "process" ? "过程" : "练习") + " · " + formatTime(s.createdAt);
}
const selected = computed(
  () =>
    state.submissions.find((s) => s.id === route.params.id) ||
    (!route.params.id
      ? state.submissions.find((s) => s.userId === userId() &&
          (!route.query.exam || (s.examId === route.query.exam && s.kind === "final")))
      : undefined),
);
const problem = computed(
  () =>
    selected.value?.problemSnapshot ||
    state.problems.find((p) => p.id === selected.value?.problemId),
);
const exam = computed(() =>
  state.exams.find((e) => e.id === selected.value?.examId),
);
const latestReport = ref<AssessmentReport | null>(null);
const report = computed(() => latestReport.value?.submission_id === selected.value?.id ? latestReport.value : null);
const loadError = ref("");
const reading = ref(false);
const allowed = computed(
  () =>
    selected.value &&
    (selected.value.userId === userId() || state.role !== "student"),
);
const released = computed(
  () => report.value?.score_visible ?? (!exam.value || exam.value.personal || exam.value.published || state.role !== "student"),
);
const score = computed(() =>
  report.value?.score != null ? report.value.score.toFixed(2) : selected.value?.scores
    ? weightedScore(
        selected.value.scores,
        problem.value?.weights || defaultWeights,
      ).toFixed(2)
    : "—",
);
const reviewDialog = ref(false),
  reason = ref(""),
  busy = ref(false);
let poll: ReturnType<typeof setInterval>;
const loading = new Set<string>();
const reviewExpired = computed(
  () => report.value ? !report.value.review_deadline || Date.now() > Date.parse(report.value.review_deadline) :
    !!selected.value &&
    Date.now() - Date.parse(selected.value.createdAt) > 48 * 3600000,
);
const statusNames: Record<string, string> = {
  ACCEPTED: "已接收",
  QUEUED: "排队中",
  TESTING: "客观测试中",
  AI_SCORING: "AI 评分中",
  PENDING_REVIEW: "等待人工复核",
  COMPLETED: "评分完成",
  SYSTEM_FAILED: "系统故障 · 不记零分",
};
const active = ref<number | null>(null);
const weakest = computed(() => {
  const scores = selected.value?.scores;
  if (!scores || Math.min(...scores) === Math.max(...scores)) return -1;
  return scores.indexOf(Math.min(...scores));
});
const vertices = (scale: number) =>
  Array.from({ length: 6 }, (_, i) => {
    const a = (i * Math.PI) / 3 - Math.PI / 2;
    return `${150 + Math.cos(a) * scale},${135 + Math.sin(a) * scale}`;
  }).join(" ");
const points = computed(() => (selected.value?.scores || []).map((score, i) => {
  const angle = (i * Math.PI) / 3 - Math.PI / 2;
  return { x: 150 + Math.cos(angle) * score * .88, y: 135 + Math.sin(angle) * score * .88 };
}));
async function refresh() {
  const item = selected.value;
  if (!item || loading.has(item.id) || isMock) return;
  loading.add(item.id);
  try {
    if (platform?.live) {
      const graded = await platform.report(item.id);
      if (selected.value?.id !== item.id) return;
      latestReport.value = graded;
      if (graded.status !== item.status || graded.grade_version !== item.version ||
          (graded.score !== null) !== Boolean(item.scores)) {
        Object.assign(item, await platform.submissionSummary(item.id));
      }
    } else {
      Object.assign(item, await api.submission(item.id));
    }
    if (selected.value?.id === item.id) loadError.value = "";
  } catch (e) {
    if (selected.value?.id === item.id) loadError.value = (e as Error).message;
  } finally {
    loading.delete(item.id);
  }
}
async function download() {
  const item = selected.value;
  if (!item) return;
  try {
    const snapshot = item.files ? item : await api.submission(item.id);
    downloadProject(item.id, snapshot.files, snapshot.explanation, snapshot.aiHistory);
  } catch (error) {
    ElMessage.error((error as Error).message);
  }
}
let paging = false;
async function loadMore() {
  if (paging || !platform?.live) return;
  const list = historyList.value;
  if (list?.clientHeight && list.scrollTop + list.clientHeight < list.scrollHeight - 150) return;
  paging = true;
  try { await platform.moreHistory(); }
  catch (error) { ElMessage.error((error as Error).message); }
  finally { paging = false; }
}
async function review() {
  if (!reason.value.trim())
    return ElMessage.warning("请填写复核理由和对应维度");
  busy.value = true;
  try {
    await api.review(selected.value!.id, reason.value.trim());
    reviewDialog.value = false;
    ElMessage.success("复核申请已提交");
    await refresh();
  } catch (e) {
    ElMessage.error((e as Error).message);
  } finally {
    busy.value = false;
  }
}
watch(() => selected.value?.id, () => {
  reviewDialog.value = false;
  reading.value = false;
  reason.value = "";
  active.value = null;
  loadError.value = "";
  refresh();
}, { immediate: true });
function revealSelection() {
  const list = historyList.value;
  const row = list?.querySelector<HTMLElement>(".active");
  if (!list || !row || !list.clientHeight) return;
  if (row.offsetTop < list.scrollTop) list.scrollTop = row.offsetTop;
  else if (row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight)
    list.scrollTop = row.offsetTop + row.offsetHeight - list.clientHeight;
}
watch(() => selected.value?.id, revealSelection, { flush: "post" });
function refreshVisible() {
  if (!document.hidden) void refresh();
}
onMounted(() => {
  revealSelection();
  window.addEventListener("focus", refreshVisible);
  poll = setInterval(() => {
    if (selected.value && (loadError.value || ["ACCEPTED","QUEUED","TESTING","AI_SCORING"].includes(selected.value.status))) refreshVisible();
  }, 2500);
});
onBeforeUnmount(() => {
  clearInterval(poll);
  window.removeEventListener("focus", refreshVisible);
});
</script>
<template>
  <PageHeading scene="chart" compact>
    <div>
      <h1>成绩与学习报告</h1>
    </div>
    <RouterLink v-if="exam?.receipt" class="text-link" :to="examOverviewPath(exam.id)">
      <Icon name="back" :size="16" />返回试卷总览
    </RouterLink>
    <el-button v-else-if="allowed && selected && !selected.examId && report?.can_practice" @click="router.push(workspacePath(selected.problemId))">
      <Icon name="code" :size="16" />继续本题
    </el-button>
    <el-button v-else @click="router.push(selected?.examId ? '/exams' : '/problems')">
      {{ selected?.examId ? '考试中心' : '探索题库' }}
    </el-button>
  </PageHeading>
  <div class="report-layout">
    <aside v-if="history.length" class="panel report-history">
      <div class="panel-heading">
        <h2>提交记录</h2>
        <span class="count-badge">{{ state.historyTotal ?? history.length }}</span>
      </div>
      <div ref="historyList" class="history-list" @scroll="loadMore">
        <button
          v-for="s in history"
          :aria-current="s.id === selected?.id ? 'page' : undefined"
          :key="s.id"
          class="history-row"
          :class="{ active: s.id === selected?.id }"
          @click="router.push('/reports/' + s.id)"
        >
          <b>{{ submissionTitle(s) }}</b
          ><span>{{ submissionTime(s) }}</span
          ><span
            class="tag"
            :class="s.status === 'COMPLETED' ? 'green' : 'orange'"
            >{{ statusNames[s.status] }}</span
          >
        </button>
      </div>
      <el-select @popup-scroll="loadMore" class="history-picker" aria-label="切换提交记录" placeholder="选择提交记录"
        :model-value="selected?.id" @change="router.push('/reports/' + $event)">
        <el-option v-for="s in history" :key="s.id" :value="s.id"
          :label="submissionTime(s) + ' · ' + submissionTitle(s)" />
      </el-select>
    </aside>
    <div v-if="selected && allowed" :key="selected.id" class="report-content">
      <section class="panel report-overview">
        <div>
          <h2>{{ problem?.title }}</h2>
          <div class="inline-tags">
            <span class="tag" :class="selected.status === 'COMPLETED' ? 'green' : 'orange'">{{ statusNames[selected.status] }}</span
            ><span class="tag gray mono">成绩 v{{ selected.version }}</span
            ><span class="muted tiny"
              >{{ formatTime(selected.createdAt) }} · 北京时间</span
            >
          </div>
          <code class="submission-id">{{ selected.id }}</code>
          <div v-if="released" class="report-actions">
            <button v-if="report?.has_solution && (!exam || (exam.personal ? exam.receipt : exam.showSolutions))"
              class="text-link" :aria-expanded="reading" @click="reading = !reading">
              <Icon name="book" :size="16" />{{ reading ? "收起题解" : "参考题解" }}
            </button>
            <ProblemDiscussions v-if="exam && !exam.personal" :problem="selected.problemId" :exam="exam.id" />
          </div>
        </div>
        <div v-if="released && report?.exam_result && report.exam_result.total > 1" class="report-score">
          <b>{{ report.exam_result.score.toFixed(2) }}</b>
          <span>全卷总分 · 已答 {{ report.exam_result.answered }}/{{ report.exam_result.total }} 题</span>
        </div>
        <div class="report-score">
          <b>{{ released ? score : "—" }}</b>
          <span v-if="report?.exam_result?.total === 1">试卷得分 / 100</span>
          <span v-else-if="report?.exam_result">本题得分 · 占 {{ report.exam_result.weight }}%</span>
          <span v-else>{{ released ? "综合得分 / 100" : "成绩尚未发布" }}</span>
        </div>
      </section>
      <ReferenceSolution v-if="reading && released && problem?.version" class="panel"
        :problem="selected.problemId" :version="problem.version" :exam="selected.examId" />
      <p v-if="loadError" role="status" class="notice">{{ loadError }}，正在重新获取报告。</p>
      <template v-if="selected.scores && released"
        ><div class="report-score-grid">
          <section class="panel radar-panel">
            <div class="panel-heading">
              <h2>六维能力画像</h2>
            </div>
            <svg
              viewBox="0 0 300 285"
              class="radar"
              role="img"
              aria-label="六维评分雷达图"
            >
              <polygon
                v-for="scale in [22, 44, 66, 88]"
                :key="scale"
                :points="vertices(scale)"
                fill="none"
                stroke="#e2e8f0"
              />
              <line
                v-for="(_, i) in dimensionNames"
                :key="i"
                x1="150"
                y1="135"
                :x2="150 + Math.cos((i * Math.PI) / 3 - Math.PI / 2) * 88"
                :y2="135 + Math.sin((i * Math.PI) / 3 - Math.PI / 2) * 88"
                stroke="#e2e8f0"
              />
              <defs>
                <linearGradient id="score-fill" x2="0" y2="1">
                  <stop stop-color="#3468e9" stop-opacity=".30" />
                  <stop offset="1" stop-color="#17b89a" stop-opacity=".12" />
                </linearGradient>
              </defs>
              <polygon class="score-shape" pathLength="1" :points="points.map(p => [p.x, p.y].join(',')).join(' ')"
                fill="url(#score-fill)" stroke="var(--blue)" stroke-width="2" />
              <circle v-for="(p, i) in points" :key="i" :cx="p.x" :cy="p.y" :r="active === i ? 6 : 3.5"
                :fill="i < 2 ? 'var(--blue)' : '#0e9589'" stroke="white" stroke-width="1.5"
                @mouseenter="active = i" @mouseleave="active = null">
                <title>{{ dimensionNames[i] }} {{ selected.scores[i] }} 分</title>
              </circle>
              <text x="150" y="25" text-anchor="middle">{{ dimensionNames[0] }}</text>
              <text x="248" y="85" text-anchor="middle">{{ dimensionNames[1] }}</text>
              <text x="248" y="192" text-anchor="middle">{{ dimensionNames[2] }}</text>
              <text x="150" y="252" text-anchor="middle">{{ dimensionNames[3] }}</text>
              <text x="50" y="192" text-anchor="middle">{{ dimensionNames[4] }}</text>
              <text x="50" y="85" text-anchor="middle">{{ dimensionNames[5] }}</text>
            </svg>
          </section>
          <section class="panel dimension-panel">
            <div class="panel-heading">
              <h2>得分明细</h2>
              <span v-if="weakest >= 0" class="focus-label">优先练习 · {{ dimensionNames[weakest] }}</span>
            </div>
            <div
              v-for="(d, i) in dimensionNames"
              :key="d"
              class="dimension-item" :class="{ highlighted: active === i }" tabindex="0"
              @mouseenter="active = i" @mouseleave="active = null" @focus="active = i" @blur="active = null"
            >
              <div>
                <span
                  ><small>D{{ i + 1 }}</small> {{ d }}</span
                ><b
                  >{{ selected.scores[i] }}
                  <small
                    >/ 100 ·
                    {{ problem?.weights[i] ?? defaultWeights[i] }}%</small
                  ></b
                >
              </div>
              <el-progress
                :percentage="selected.scores[i]"
                :show-text="false"
                :stroke-width="5"
                :color="i < 2 ? 'var(--blue)' : 'var(--mint)'"
              />
            </div>
            <div v-if="!report || report.grading_method === 'hybrid'" class="dimension-note">
              <span class="legend-dot" />客观测试 D1–D2
              <span class="legend-dot light" /> AI 建议 D3–D6
            </div>
          </section>
        </div>
      </template>
      <section v-else class="panel pending-report">
        <Icon
          :name="selected.status === 'SYSTEM_FAILED' ? 'warning' : 'clock'"
          :size="38"
        />
        <h2>
          {{
            isMock ? "演示模式不执行评分" : !released ? "教师尚未公布本场成绩" : statusNames[selected.status]
          }}
        </h2>

        <p v-if="released && report?.grading_note">{{ report.grading_note }}</p>
        <div v-if="!isMock && released && ['QUEUED','TESTING','AI_SCORING','ACCEPTED'].includes(selected.status)" class="pipeline">
          <span
            v-for="s in ['QUEUED', 'TESTING', 'AI_SCORING', 'COMPLETED']"
            :key="s"
            :class="{ current: selected.status === s }"
            >{{ statusNames[s] }}</span
          >
        </div>
      </section>
      <section v-if="released && report && report.dimensions.length" class="panel evidence-panel">
        <div class="panel-heading">
          <h2>评分依据与改进建议</h2>
          <span class="tag gray">{{ report.scoring_version }}</span>
        </div>
        <div v-if="report.ai_points != null && report.ai_points_possible != null" class="evidence-item">
          <div>
            <h3>AI 评阅加权得分</h3>
            <p>D3–D6<template v-if="report.model"> · {{ report.model }}</template></p>
          </div>
          <b>{{ report.ai_points }} / {{ report.ai_points_possible }}</b>
        </div>
        <div v-for="dimension in report.dimensions" :key="dimension.id" class="evidence-item">
          <span class="evidence-icon"><Icon :name="['D1', 'D2'].includes(dimension.id) ? 'shield' : 'sparkles'" /></span>
          <div style="min-width: 0; overflow-wrap: anywhere">
            <h3>{{ dimension.id }} · {{ dimensionNames[Number(dimension.id.slice(1)) - 1] }}</h3>
            <GradeEvidence :dimension="dimension" />
          </div>
          <b>{{ dimension.score }} / 100</b>
        </div>
      </section>
      <template v-if="selected.scores && released">
        <section v-if="selected.adjustment" class="notice">
          <b
            >人工复核已调整 · 原始得分
            {{ weightedScore(selected.adjustment.oldScores, problem?.weights).toFixed(2) }}</b
          >
          <p>
            {{ selected.adjustment.reason }} ·
            {{ selected.adjustment.operator }} ·
            {{ formatTime(selected.adjustment.time) }}
          </p>
        </section>
        <section class="panel report-meta">
          <div>
            <h3>成绩版本与复核</h3>
            <p>
              题目 <span class="mono">{{ problem?.version }}</span>
              <template v-if="report"> · {{ report.scoring_version }}<template v-if="report.model"> · 模型 {{ report.model }}</template></template>
              <template v-else-if="!platform?.live && isMock"> · 演示数据</template>
            </p>
            <details v-if="report?.provenance" class="tiny muted">
              <summary>查看评分追溯信息</summary>
              <p>提交代码 SHA-256 <code style="overflow-wrap:anywhere">{{ report.provenance.code_sha256 }}</code></p>
              <p>隐藏验收版本 <code style="overflow-wrap:anywhere">{{ report.provenance.test_version }}</code></p>
              <p>评分提示版本 <code style="overflow-wrap:anywhere">{{ report.provenance.prompt_version }}</code></p>
              <p>量规 {{ report.provenance.rubric_version }} · 题目 {{ report.provenance.problem_version }}</p>
            </details>
            <p v-if="report?.review_deadline && !reviewExpired && !selected.review && selected.userId === userId()">
              复核截止 {{ formatTime(report.review_deadline) }}
            </p>
          </div>
          <div class="button-row">
            <el-button @click="download"><Icon name="download" :size="15" />项目快照</el-button
            ><el-button
              v-if="selected.userId === userId()"
              :disabled="!!selected.review || reviewExpired"
              @click="reviewDialog = true"
              >{{
                selected.review
                  ? "已申请复核"
                  : reviewExpired
                    ? "复核期限已结束"
                    : "申请复核"
              }}</el-button
            >
          </div>
        </section></template
      >
    </div>
    <el-empty v-else-if="route.query.exam" description="本场考试暂无可查看的答卷报告" />
    <el-empty v-else description="暂无可查看的提交报告"
      ><el-button type="primary" @click="router.push('/problems')"
        >开始第一次练习</el-button
      ></el-empty
    >
  </div>
  <el-dialog v-model="reviewDialog" title="申请成绩复核" width="min(540px, 94vw)">
    <el-input
      v-model="reason"
      aria-label="复核理由与相关证据"
      type="textarea"
      :rows="5"
      maxlength="1000"
      show-word-limit
      placeholder="请指出需要复核的维度和相关证据"
    /><template #footer
      ><el-button @click="reviewDialog = false">取消</el-button
      ><el-button type="primary" :loading="busy" @click="review"
        >提交复核申请</el-button
      ></template
    ></el-dialog
  >
</template>

<style scoped>
.report-layout:not(:has(.report-history)) { display: block; }
.report-history { min-width: 0; position: sticky; top: 12px; }
.history-list { position: relative; display: grid; gap: 6px; max-height: calc(100dvh - 96px); overflow: auto; }
.history-picker { display: none; }
.submission-id { display: block; margin-top: 8px; }
.report-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.report-actions button { min-height: 36px; }
.report-actions button[aria-expanded=true] { font-weight: 600; }
.history-row {
  display: block;
  text-align: left;
  padding: 16px;
  border-radius: 13px;
  border: 0;
  background: transparent;
  color: var(--ink);
  font-size: 14px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.history-row:hover { background: #f4f8fc; }
.history-row.active { color: #1748b0; background: #edf4ff; }
.history-row span:not(.tag) { display: block; font-size: 12px; margin: 5px 0 8px; color: var(--secondary); }
.report-overview { padding: 12px 0 24px; border-bottom: 1px solid var(--line); }
.report-overview h2, .evidence-item h3, .report-meta h3 { color: var(--ink); }
.report-score b { color: var(--blue); font-weight: 600; font-variant-numeric: tabular-nums; }
.report-score > span, .dimension-item small, .dimension-note, .report-meta p {
  color: var(--secondary);
  font-size: 12px;
  line-height: 1.7;
}
.radar text { font-size: 12px; fill: var(--secondary); }
.score-shape { stroke-dasharray: 1; animation: draw-score .65s var(--ease-out); }
@keyframes draw-score { from { stroke-dashoffset: 1; fill-opacity: 0; } }
.radar circle { transition: r .16s ease; }
.dimension-item { border-radius: 8px; transition: background-color .16s ease; }
.dimension-item.highlighted { background: #f0f6ff; box-shadow: 0 0 0 5px #f0f6ff; }
.focus-label { color: #a45418; font-size: 13px; }
@media (prefers-reduced-motion: no-preference) {
  .report-score b { display: inline-block; animation: score-in .55s var(--ease-out); }
  @keyframes score-in { from { opacity: 0; } }
}
.dimension-item, .dimension-note, .evidence-item, .report-meta { padding-inline: 0; }
.dimension-item > div:first-child, .dimension-item b { color: var(--ink); font-size: 14px; }
.legend-dot { background: var(--blue); width: 7px; height: 7px; }
.legend-dot.light { background: var(--mint); }
.evidence-item h3, .report-meta h3 { font-size: 15px; }
.evidence-item > b { font-size: 16px; color: #2553ae; }
.evidence-item :deep(p) { font-size: 14px; color: #495f7e; line-height: 1.7; }
.evidence-item :deep(code) { padding: 6px 10px; background: #f4f7fc; display: block; border-radius: 6px; }
.report-meta { flex-wrap: wrap; }
.report-meta > div { min-width: 0; overflow-wrap: anywhere; }
@media (max-width: 1024px) {
  .report-layout { grid-template-columns: minmax(0,1fr); }
  .report-history { position: static; }
  .report-history .panel-heading, .history-list { display: none; }
  .history-picker { display: block; }
  .report-overview { padding-top: 0; }
}
@media (max-width: 760px) {
  .report-score { text-align: left; }
  .report-overview .tiny { font-size: 12px; }
  .report-score-grid { gap: 6px; }
  .dimension-panel { order: -1; }
  .report-content { gap: 12px; }
  .report-overview { padding-bottom: 14px; }
  .evidence-item { gap: 8px; flex-wrap: wrap; }
  .evidence-item > b { font-size: 14px; }
  .evidence-icon { display: none; }
  .report-meta .el-button { font-size: 13px; }
}
</style>

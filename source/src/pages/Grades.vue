<script setup lang="ts">
import LoadState from "../components/LoadState.vue";
import PageHeading from "../components/PageHeading.vue";
import { ref, computed, onMounted, onBeforeUnmount, toRefs, watch } from "vue";
import { useListView } from "../listView";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { state } from "../store";
import { dimensionNames, formatTime, weightedScore } from "../domain";
import GradeEvidence from "../components/GradeEvidence.vue";
import Icon from "../components/Icon.vue";
import { request } from "../services/api";
import { errorText, allPages, showError, type FinalSubmission, type GradeRow, type ProcessRecord } from "../services/management";
import type { Exam, Submission } from "../types";
import type { AssessmentReport } from "../services/contracts";

const loadError = ref("");
const route = useRoute();
const router = useRouter();
const exams = computed(() => state.exams.filter(e => !e.personal && Array.isArray(e.participantIds) &&
  !["已归档", "草稿"].includes(e.status)));
const ready = ref(false);
const filters = ["全部状态", "未交卷", "未作答", "已评分", "待评分", "待复核"];
const { view, table } = useListView("grades", { examId: "", filter: filters[0], studentId: "" }, ready);
const { examId, filter, studentId } = toRefs(view);
const requested = exams.value.find(e => e.id === route.query.exam)?.id;
if ((requested && requested !== examId.value) || !exams.value.some(e => e.id === examId.value)) {
  examId.value = requested || exams.value[0]?.id || "";
  studentId.value = "";
  filter.value = filters[0];
}
if (!filters.includes(filter.value)) filter.value = filters[0];
const exam = computed(() => exams.value.find(e => e.id === examId.value));
const shareSolutions = ref(false);
watch(examId, () => { shareSolutions.value = false; });
const allRows = ref<GradeRow[]>([]);
const shown = computed(() => allRows.value.filter(r => filter.value === "全部状态" || r.status === filter.value));
const average = computed(() => {
  const graded = allRows.value.filter(r => r.status === "已评分" && r.score != null);
  return graded.length ? (graded.reduce((sum, r) => sum + r.score!, 0) / graded.length).toFixed(2) : "—";
});
const unresolved = computed(() => allRows.value.some(row => ["待评分", "待复核"].includes(row.status)));
const dialog = ref(false);
const selected = ref<GradeRow>();
const selectedId = ref("");
const part = computed(() => selected.value?.submissions.find(s => s.id === selectedId.value));
const scores = ref<(number | undefined)[]>([]);
const weights = ref<number[]>([]);
const reason = ref("");
const report = ref<AssessmentReport>();
const candidateEvidence = ref<Submission>();
const records = ref<ProcessRecord[]>();
const processStatus: Record<string, string> = {
  queued: "排队中", running: "执行中", done: "已完成", failed: "执行失败",
  review: "待复核", cancelled: "已取消", code_error: "测试未通过",
};
const busy = ref(false);
const loading = ref(false);
const refreshing = ref(false);
const canAdjust = computed(() => !!part.value && !loading.value && ["COMPLETED","PENDING_REVIEW","SYSTEM_FAILED"].includes(part.value.status));
const adjustedScore = computed(() => {
  if (scores.value.length !== 6 || !scores.value.every(s => typeof s === "number" && Number.isFinite(s) && s >= 0 && s <= 100) || weights.value.length !== 6) return null;
  return weightedScore(scores.value as number[], weights.value);
});

const ended = ref(false);
async function refresh() {
  const id = examId.value;
  if (!id) return;
  refreshing.value = true;
  loadError.value = "";
  try {
    const [rows, clock] = await Promise.all([
      allPages<GradeRow>("/exams/" + encodeURIComponent(id) + "/grades"),
      request<{ server_time: string; deadline: string }>("GET","/exams/" + encodeURIComponent(id) + "/clock"),
    ]);
    if (examId.value === id) {
      allRows.value = rows;
      ended.value = Date.parse(clock.server_time) >= Date.parse(clock.deadline);
      ready.value = true;
    }
  } catch (e) { if (examId.value === id) loadError.value = errorText(e); }
  finally { if (examId.value === id) refreshing.value = false; }
}
let timer: ReturnType<typeof setInterval>;
function update() {
  if (!dialog.value && !busy.value && !refreshing.value && !document.hidden) void refresh();
}
onMounted(() => {
  void refresh();
  window.addEventListener("focus", update);
  timer = setInterval(() => {
    if (!ended.value || allRows.value.some(row => row.status === "待评分")) update();
  }, 15000);
});
onBeforeUnmount(() => {
  clearInterval(timer);
  window.removeEventListener("focus", update);
});

function title(item: FinalSubmission) {
  return item.title || (exam.value?.snapshots || state.problems).find(p => p.id === item.problemId)?.title || item.problemId;
}
async function edit(row: GradeRow) {
  studentId.value = row.user_id;
  selected.value = row;
  selectedId.value = row.submissions[0]?.id || "";
  reason.value = "";
  records.value = undefined;
  dialog.value = true;
  await Promise.all([loadPart(), loadRecords(row)]);
}
async function loadRecords(row: GradeRow) {
  try {
    const result = await request<{items: ProcessRecord[]}>("GET", "/exams/" + encodeURIComponent(examId.value) + "/process-records?user_id=" + encodeURIComponent(row.user_id));
    if (selected.value?.user_id === row.user_id && dialog.value) records.value = result.items;
  } catch (e) { showError(e); }
}
let loadSequence = 0;
async function loadPart() {
  const id = selectedId.value;
  const sequence = ++loadSequence;
  scores.value = [];
  weights.value = [];
  reason.value = "";
  report.value = undefined;
  candidateEvidence.value = undefined;
  if (!id) { loading.value = false; return; }
  loading.value = true;
  try {
    const path = "/submissions/" + encodeURIComponent(id);
    const [snap, feedback] = await Promise.all([request<Submission>("GET", path), request<AssessmentReport>("GET", path + "/report")]);
    if (sequence !== loadSequence || !dialog.value) return;
    Object.assign(part.value!, {version: snap.version, status: snap.status, scores: snap.scores});
    weights.value = snap.problemSnapshot?.weights || [];
    scores.value = dimensionNames.map((_, i) => snap.scores?.[i] ?? feedback.dimensions.find(d => d.id === "D" + (i + 1))?.score);
    report.value = feedback;
    candidateEvidence.value = snap;
  } catch (e) { if (sequence === loadSequence) showError(e); }
  finally { if (sequence === loadSequence) loading.value = false; }
}
async function confirm() {
  const item = part.value;
  if (!item || !canAdjust.value || adjustedScore.value == null || !reason.value.trim()) return ElMessage.warning("请填写全部维度和调整理由");
  busy.value = true;
  try {
    await request("POST", "/submissions/" + encodeURIComponent(item.id) + "/adjustments", {
      grade_version: item.version, dimensions: scores.value, reason: reason.value.trim(),
    });
    dialog.value = false;
    await refresh();
    ElMessage.success("复核记录已保存");
  } catch (e) { showError(e); } finally { busy.value = false; }
}
async function publish() {
  const current = exam.value;
  if (!current) return;
  try {
    const share = current.published || shareSolutions.value;
    const message = current.published ? "本场考生将可以查看已填写的参考题解。"
      : share ? "成绩和已填写的参考题解将同时对本场考生开放。" : "本次仅公布成绩，之后仍可开放参考题解。";
    await ElMessageBox.confirm(message, current.published ? "开放参考题解" : "确认发布成绩");
    busy.value = true;
    const updated = await request<Exam>("POST", "/exams/" + encodeURIComponent(current.id) + "/grades/publish?view=summary", { showSolutions: share });
    Object.assign(current, updated);
    await refresh();
    ElMessage.success(share ? "参考题解已开放" : "成绩已发布");
  } catch (e) { showError(e); await refresh(); } finally { busy.value = false; }
}
async function exportCSV() {
  const id = examId.value;
  if (!id) return;
  try {
    const { download_url } = await request<{download_url:string}>("POST", "/exams/" + encodeURIComponent(id) + "/grades/exports", {});
    const response = await fetch(download_url, {credentials: "same-origin"});
    if (!response.ok) throw new Error("成绩导出失败，请刷新后重试");
    const url = URL.createObjectURL(await response.blob());
    const a = document.createElement("a");
    a.href = url; a.download = "班级成绩-" + id + ".csv"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e) { showError(e); }
}
</script>
<template>
  <PageHeading scene="chart" compact>
    <div>
      <h1>班级成绩与复核</h1>
    </div>
    <div class="button-row" v-if="exams.length">
      <el-button :disabled="!examId" @click="exportCSV"
        ><Icon name="download" :size="16" />导出 CSV</el-button
      ><el-button
        type="primary"
        :loading="busy" :disabled="!!loadError || !exam || !ended || !allRows.length || unresolved || exam.published || refreshing"
        @click="publish"
        >{{ exam?.published ? "成绩已发布" : "发布成绩" }}</el-button
      >
    </div>
  </PageHeading>
  <el-empty v-if="!exams.length" description="暂无已发布的考试">
    <RouterLink to="/exams/new" class="text-link">创建班级考试</RouterLink>
  </el-empty>
  <template v-else>
  <section class="panel filter-panel">
    <div class="filter-row">
      <el-select :model-value="examId" aria-label="选择考试" style="width: 350px"
        @change="router.replace({ query: { exam: $event } })"
        ><el-option
          v-for="e in exams"
          :key="e.id"
          :label="e.title"
          :value="e.id" /></el-select
      ><span class="tag blue">{{
        exam?.published ? "成绩已发布" : !ended ? "考试未结束" : unresolved ? "有未完成的评分" : "待发布成绩"
      }}</span>
      <el-checkbox v-if="exam && ended && !exam.published" v-model="shareSolutions">同时开放参考题解</el-checkbox>
      <button v-else-if="exam?.published && !exam.showSolutions" class="text-link" :disabled="busy" @click="publish">开放参考题解</button>
      <span v-else-if="exam?.showSolutions" class="muted tiny">参考题解已开放</span>
    </div>
  </section>
  <div class="stats-grid">
    <div
      v-for="s in [
        { title: '已交卷', value: allRows.filter(r => r.status !== '未交卷').length, icon: 'file', max: allRows.length },
        {
          title: '待评分',
          value: allRows.filter((r) => r.status === '待评分').length,
          icon: 'clock', max: allRows.length,
        },
        {
          title: '待复核',
          value: allRows.filter((r) => r.status === '待复核').length,
          icon: 'list', max: allRows.length,
        },
        { title: '已评分平均分', value: average, icon: 'chart', max: 100 },
      ]"
      :key="s.title"
      class="stat-card"
    >
      <div class="stat-top">
        <span>{{ s.title }}</span
        ><Icon :name="s.icon" />
      </div>
      <div class="stat-number">{{ s.value }}</div>
      <div v-if="allRows.length && s.value !== '—'" class="stat-bar" aria-hidden="true"
        :style="{ '--portion': (Number(s.value) / s.max) * 100 + '%' }" />
    </div>
  </div>
  <section class="panel">
    <div class="panel-heading">
      <h2>学生成绩</h2>
      <div class="button-row">
        <el-select v-model="filter" aria-label="成绩状态" style="width: 148px"
          ><el-option
            v-for="s in filters"
            :key="s"
            :label="s + ' · ' + (s === '全部状态' ? allRows.length : allRows.filter(r => r.status === s).length)"
            :value="s"
        /></el-select>
        <el-button :loading="refreshing" @click="refresh"><Icon name="refresh" :size="15" />刷新</el-button>
      </div>
    </div>
    <LoadState v-if="(refreshing && !allRows.length) || loadError" :error="loadError" @retry="refresh" />
    <div v-else ref="table" class="table-scroll grade-table">
      <table class="stacked-table">
        <thead>
          <tr>
            <th>学生</th>
            <th>用户编号</th>
            <th>需求达成</th>
            <th>综合得分</th>
            <th>成绩状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in shown" :key="r.user_id" :aria-current="studentId === r.user_id ? 'true' : undefined"
            :class="{ 'needs-review': r.status === '待复核' }">
            <td>
              <span class="person-cell"
                ><span class="avatar small">{{ r.nickname[0] }}</span
                >{{ r.nickname }}</span
              >
            </td>
            <td data-label="用户编号" class="mono">{{ r.user_id }}</td>
            <td data-label="需求达成">{{ r.dimensions?.[0] ?? "—" }}</td>
            <td data-label="综合得分">
              <b class="score-text">{{
                r.score == null ? "—" : r.score.toFixed(2)
              }}</b>
            </td>
            <td data-label="成绩状态">
              <span
                class="tag"
                :class="
                  r.status === '已评分'
                    ? 'green'
                    : r.status === '待评分'
                      ? 'gray'
                      : 'orange'
                "
                >{{ r.status }}</span
              >
            </td>
            <td data-label="操作">
              <button class="text-link" @click="edit(r)">
                {{ r.status === "待评分" ? "人工处理" : "查看与复核" }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <el-empty v-if="!shown.length" description="暂无符合条件的成绩" />
    </div>
  </section>
  </template>
  <el-dialog v-model="dialog" class="review-dialog" title="评分复核与调整" width="min(720px,94vw)">
    <h3>{{ selected?.nickname }}</h3>
    <div v-if="loading" role="status">正在读取答卷…</div>
    <el-select v-if="selected?.submissions.length" v-model="selectedId" @change="loadPart" placeholder="选择题目">
      <el-option v-for="s in selected.submissions" :key="s.id" :value="s.id" :label="title(s)" />
    </el-select>
    <template v-if="part && report">
      <p><router-link :to="'/reports/' + part.id">查看本题完整报告</router-link></p>
      <p v-if="candidateEvidence?.review" class="notice"><b>学生复核申请</b> {{ candidateEvidence.review }}</p>
      <details v-if="candidateEvidence" :open="candidateEvidence.problemSnapshot?.requiresHumanReview">
        <summary>{{ candidateEvidence.problemSnapshot?.requiresHumanReview ? "学生独立研判与验证证据" : "查看答卷与验证说明" }}</summary>
        <p v-for="criterion in candidateEvidence.problemSnapshot?.acceptance?.filter(a => a.id.startsWith('H-'))" :key="criterion.id">{{ criterion.expected }}</p>
        <pre>{{ candidateEvidence.explanation || "未填写验证说明" }}</pre>
        <details v-for="(content, path) in candidateEvidence.files" :key="path"><summary>{{ path }}</summary>
          <pre>{{ content }}</pre>
        </details>
      </details>
      <p v-if="report.grading_note">{{ report.grading_note }}</p>
      <details v-if="report.dimensions.length">
        <summary>逐项评分依据</summary>
        <section v-for="dimension in report.dimensions" :key="dimension.id">
          <b>{{ dimension.id }} · {{ dimensionNames[Number(dimension.id.slice(1)) - 1] }} · {{ dimension.score }} 分</b>
          <GradeEvidence :dimension="dimension" />
        </section>
      </details>
      <div v-if="canAdjust" class="grade-adjustments">
        <label v-for="(d, i) in dimensionNames" :key="d">{{ d }}<el-input-number v-model="scores[i]" :min="0" :max="100" :precision="2"/></label>
      </div>
      <template v-if="canAdjust">
        <p>调整后本题得分 <b>{{ adjustedScore?.toFixed(2) ?? '—' }}</b></p>
        <el-input v-model="reason" type="textarea" :rows="3" placeholder="填写调整理由、对应代码或测试证据（必填）" />
      </template>
    </template>
    <h3>作答过程记录</h3>
    <p v-if="records?.length === 0" class="muted">暂无作答记录</p>
    <details v-for="rec in records" :key="rec.id">
      <summary>{{ {grade:'提交评测',ai:'AI 助手',run:'公开测试',full_check:'原仓完整验证'}[rec.kind] }} · {{ rec.problem_id }} · {{ processStatus[rec.status] || rec.status }}</summary>
      <p v-for="(event,index) in rec.events" :key="index">{{ formatTime(event.at) }} · {{ event.event }} {{ event.detail }}</p>
    </details>
    <template #footer><el-button @click="dialog = false">关闭</el-button>
      <el-button v-if="canAdjust" type="primary" :loading="busy" :disabled="adjustedScore == null || !reason.trim()" @click="confirm">保存复核记录</el-button>
    </template>
  </el-dialog>
</template>

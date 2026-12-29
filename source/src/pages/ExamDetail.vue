<script setup lang="ts">
import LoadState from "../components/LoadState.vue";
import PageHeading from "../components/PageHeading.vue";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { openWorkspaceWindow } from "../workspaceWindow";
import { state } from "../store";
import { examNow, formatCountdown, secondsLeft } from "../examClock";
import { aiStrengthLabels, formatAIQuota, formatTime } from "../domain";
import { isMock, request } from "../services/api";
import { backend } from "../services/contracts";
import { errorText, showError } from "../services/management";
import Icon from "../components/Icon.vue";

interface Progress {
  total: number;
  online: number;
  submitted: number;
  items: { user_id: string; nickname: string; submitted_at?: string; saved_at?: string; online: boolean }[];
}
const loadError = ref("");
const route = useRoute();
const router = useRouter();
const exam = computed(() => state.exams.find(e => e.id === route.params.id));
const managing = computed(() => exam.value?.canManage && !exam.value.personal);
const started = computed(() => exam.value?.status === "进行中" || (isMock && exam.value?.id === "exam-1"));
const monitoring = computed(() => managing.value && ["进行中", "已结束", "成绩已发布"].includes(exam.value?.status || ""));
const answering = computed(() => started.value && !managing.value && !exam.value?.receipt && exam.value?.participating !== false);
const resumeIndex = computed(() => exam.value?.problemIds.findIndex(id => id === exam.value?.resumeProblemId) ?? -1);
const rulesOpen = ref(false);
const now = ref(0);
watch(answering, (active, _, onCleanup) => {
  if (!active) return;
  const update = () => { now.value = examNow(exam.value?.id); };
  update();
  const tick = setInterval(update, 1000);
  onCleanup(() => clearInterval(tick));
}, { immediate: true });
const agreed = ref(false);
const busy = ref(false);
const progress = ref<Progress>();
const loading = ref(false);
const search = ref("");
const rows = computed(() => progress.value?.items.filter(row => row.nickname.includes(search.value.trim())) || []);
let timer: ReturnType<typeof setTimeout>;

async function refresh(reloadPaper = true) {
  const paper = exam.value;
  if (!paper || isMock || loading.value || document.hidden) return;
  clearTimeout(timer);
  loading.value = true;
  loadError.value = "";
  try {
    if (reloadPaper) Object.assign(paper, await backend.exams.detail(paper.id));
    if (managing.value && !["草稿", "已归档"].includes(paper.status)) {
      progress.value = await request<Progress>("GET", "/exams/" + paper.id + "/progress");
      paper.submittedCount = progress.value.submitted;
    }
  } catch (error) {
    if (managing.value && !progress.value) loadError.value = errorText(error);
    else showError(error);
  } finally {
    loading.value = false;
    if (exam.value === paper && ["已发布", "进行中"].includes(paper.status)) {
      const boundary = Date.parse(paper.status === "已发布" ? paper.start : paper.end);
      const delay = Math.max(1000, boundary - Date.parse(paper.serverTime!) + 150);
      timer = setTimeout(() => refresh(true), Math.min(delay, managing.value ? 20000 : 60000));
    }
  }
}
function resume() { void refresh(); }
function onWorkspaceExit(event: MessageEvent) {
  if (event.origin === location.origin && event.data?.type === "codelab-exam-exit" &&
      event.data.examId === exam.value?.id) resume();
}
onMounted(() => {
  void refresh(false);
  window.addEventListener("focus", resume);
  window.addEventListener("message", onWorkspaceExit);
  document.addEventListener("visibilitychange", resume);
});
onBeforeUnmount(() => {
  clearTimeout(timer);
  window.removeEventListener("focus", resume);
  window.removeEventListener("message", onWorkspaceExit);
  document.removeEventListener("visibilitychange", resume);
});
async function change(publish: boolean) {
  const paper = exam.value;
  if (!paper || busy.value) return;
  busy.value = true;
  try {
    if (publish) {
      await ElMessageBox.confirm("发布后将固定试题和参加名单。", "发布考试", { confirmButtonText: "确认发布" });
      await backend.exams.publish(paper.id);
    } else {
      const { value } = await ElMessageBox.prompt("填写取消原因", "取消考试", {
        inputPattern: /\S/, inputErrorMessage: "请输入原因", confirmButtonText: "确认取消", cancelButtonText: "返回",
      });
      await backend.exams.cancel(paper.id, value.trim());
    }
    await refresh();
    ElMessage.success(publish ? "考试已发布" : "已取消考试");
  } catch (error) { showError(error); }
  finally { busy.value = false; }
}
function enter() {
  const paper = exam.value;
  if (paper?.problemIds.length) openWorkspaceWindow(paper.resumeProblemId || paper.problemIds[0], paper.id);
}
</script>

<template>
  <el-empty v-if="!exam" description="考试不存在或无权访问" />
  <template v-else>
    <PageHeading scene="calendar" compact>
      <div>
        <RouterLink class="text-link" :to="{ path: '/exams', query: { room: route.query.room } }"><Icon name="back" :size="16" />考试中心</RouterLink>
        <h1>{{ exam.title }}</h1>
      </div>
      <span class="tag" :class="started ? 'green' : 'blue'">{{ exam.receipt ? "已交卷" : exam.status }}</span>
    </PageHeading>
    <div class="paper-layout" :class="{ monitoring, compact: monitoring && !rulesOpen }">
      <section class="panel paper-info" :class="{ 'actions-first': monitoring || exam.receipt || (answering && resumeIndex >= 0) }">
        <h2>{{ exam.className }}</h2>
        <div class="exam-time-row">
          <Icon name="calendar" :size="17" />
          <template v-if="exam.status === '草稿' && exam.durationMinutes">发布后立即开始</template>
          <template v-else>{{ formatTime(exam.start) }} — {{ formatTime(exam.end) }}（北京时间）</template>
        </div>
        <div v-if="answering" class="answer-position">
          <span role="timer"><Icon name="clock" :size="16" />剩余 {{ formatCountdown(secondsLeft(exam.end, now)) }}</span>
          <span v-if="resumeIndex >= 0">上次作答 · 第 {{ resumeIndex + 1 }} 题</span>
        </div>
        <dl v-if="!monitoring || rulesOpen">
          <dt>考试安排</dt><dd>{{ exam.problemCount ?? exam.problemIds.length }} 道题 · {{ exam.durationMinutes ?? Math.round((Date.parse(exam.end) - Date.parse(exam.start)) / 60000) }} 分钟</dd>
          <template v-if="managing && exam.status === '草稿'">
            <dt>参加考生</dt><dd>{{ exam.selectedParticipants ? exam.selectedParticipants.length + " 人" : "全班" }}</dd>
          </template>
          <dt>AI 额度</dt><dd>{{ exam.model === "course-coder-v1" ? "平台默认" : exam.model }} · {{ formatAIQuota(exam.requests, exam.tokens) }}</dd>
          <dt>辅助范围</dt><dd>{{ exam.aiContext }} · {{ aiStrengthLabels[exam.aiStrength || "high"] }}</dd>
          <dt>交付内容</dt><dd>{{ exam.deliverables.join("、") }}</dd>
        </dl>
        <div v-if="managing" class="actions">
          <button v-if="monitoring" class="text-link" :aria-expanded="rulesOpen" @click="rulesOpen = !rulesOpen">
            考试规则与题目<Icon name="down" :size="16" />
          </button>
          <el-button v-if="['草稿', '已发布'].includes(exam.status)" :disabled="busy" @click="change(false)">取消考试</el-button>
          <el-button v-if="exam.status === '草稿'" :disabled="busy" @click="router.push('/exams/new?draft=' + exam.id)">编辑草稿</el-button>
          <el-button v-if="exam.status === '草稿'" type="primary" :loading="busy" @click="change(true)">发布考试</el-button>
          <el-button v-else-if="exam.status !== '已归档'" type="primary" :link="monitoring && started" @click="router.push('/grades?exam=' + exam.id)">查看成绩</el-button>
        </div>
        <div v-else-if="exam.receipt" class="actions">
          <span>回执 {{ exam.receipt }}</span>
          <el-button v-if="exam.published" type="primary" @click="router.push({ path: '/reports', query: { exam: exam.id } })">查看成绩</el-button>
          <el-button @click="enter">查看只读工作台</el-button>
        </div>
        <template v-else-if="exam.participating !== false">
          <p class="rule">请独立作答。交卷后不可修改，到时自动提交已同步的内容。</p>
          <el-checkbox v-model="agreed">我已阅读并理解上述考试规则</el-checkbox>
          <div class="actions">
            <el-button type="primary" :disabled="!agreed || !started || !exam.problemIds.length" @click="enter">
              {{ started ? (exam.resumeProblemId ? "继续作答" : "进入考试") : exam.status === "已发布" ? "等待开考" : exam.status }}
            </el-button>
          </div>
        </template>
      </section>
      <section v-if="!monitoring || rulesOpen" class="panel paper-list">
        <h2>考试题目</h2>
        <p v-if="!exam.problemIds.length" class="muted">开考后显示</p>
        <div v-for="(id, i) in exam.problemIds" :key="id" class="question">
          <span>{{ i + 1 }}</span>
          <b>{{ exam.snapshots?.find(p => p.id === id)?.title || id }}</b>
          <span v-if="id === exam.resumeProblemId && !exam.receipt" class="tag blue">上次作答</span>
          <span>{{ exam.weights[i] }}%</span>
        </div>
      </section>
    </div>
    <LoadState v-if="managing && !progress && !isMock && !['草稿','已归档'].includes(exam.status)"
      :error="loadError" @retry="refresh()" />
    <section v-if="managing && progress && !['草稿','已归档'].includes(exam.status)" class="panel roster">
      <div class="panel-heading">
        <h2>考试进度</h2>
        <span>在线 {{ progress.online }} · 已交卷 {{ progress.submitted }} / {{ progress.total }}</span>
        <el-input v-model="search" placeholder="搜索学生" clearable />
        <el-button :loading="loading" @click="refresh()">刷新</el-button>
      </div>
      <div class="table-scroll">
        <table class="stacked-table">
          <thead><tr><th>学生</th><th>状态</th><th>上次保存</th><th>交卷时间</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.user_id">
            <td>{{ row.nickname }}</td>
            <td data-label="状态"><span class="tag" :class="row.submitted_at ? 'blue' : row.online ? 'green' : 'gray'">
              {{ row.submitted_at ? "已交卷" : row.online ? "作答中" : row.saved_at ? "离线" : "未进入" }}
            </span></td>
            <td data-label="上次保存">{{ row.saved_at ? formatTime(row.saved_at) : "—" }}</td>
            <td data-label="交卷时间">{{ row.submitted_at ? formatTime(row.submitted_at) : "—" }}</td>
          </tr></tbody>
        </table>
        <el-empty v-if="!rows.length" description="暂无匹配的学生" />
      </div>
    </section>
  </template>
</template>

<style scoped>
.paper-layout { display:grid; grid-template-columns:minmax(0, 1.6fr) minmax(300px, 1fr); gap:clamp(26px,5vw,86px); align-items:start; }
.paper-info, .paper-list { padding:6px 0; overflow-wrap:anywhere; }
.paper-info { display:flex; flex-direction:column; min-width:0; }
.paper-layout.compact { display:block; }
.actions-first dl { order:1; }
.actions-first .actions { margin:6px 0 14px; }
.monitoring .actions { justify-content:space-between; margin:0; }
.monitoring .actions .is-link { box-shadow:none; }
.monitoring .actions .text-link { min-height:40px; color:var(--secondary); }
.monitoring [aria-expanded="true"] svg { transform:rotate(180deg); }
.answer-position, .answer-position span { display:flex; align-items:center; gap:6px; }
.answer-position { gap:12px; flex-wrap:wrap; margin:6px 0 14px; color:var(--blue); font-variant-numeric:tabular-nums; }
.paper-info .rule { margin-top:12px; }
.paper-info .el-checkbox { align-self:flex-start; }
.paper-info .exam-time-row { font-size:14px; margin:12px 0; padding:0; flex-wrap:wrap; }
dl { display:grid; grid-template-columns:6em minmax(0, 1fr); gap:13px; padding:20px 0; border-block:1px solid var(--line); }
dt, .roster .panel-heading span { color:#61718c; }
dd { margin:0; }
.actions, .roster .panel-heading { display:flex; flex-wrap:wrap; align-items:center; gap:12px; }
.actions { margin-top:18px; }
.actions .el-button + .el-button { margin-left:0; }
.rule { text-wrap: balance; line-height:1.8; margin-bottom:6px; }
.paper-list h2 { margin-bottom:14px; }
.paper-info h2, .paper-list h2 { font-size: 19px; color: var(--ink); }
.question > span:first-child { font-weight:600; color:var(--blue); font-variant-numeric:tabular-nums; }
.question > span:last-child { color:var(--ink); }
.paper-info dl { gap:18px; line-height:1.65; }
.paper-info dd { color:var(--ink); font-weight:500; text-wrap:balance; }
.actions .el-button { height:40px; }
.roster { border-top:1px solid var(--line); padding-top:18px; }

.question { display:flex; gap:14px; padding:14px 0; line-height:1.6; color:#63758f; border-top:1px solid var(--line); }
.question b { flex:1; color:#233858; }
.roster { margin-top:20px; }
.roster h2 { margin-right:auto; }
.roster .el-input { max-width:170px; }
@media (max-width:760px) {
  .roster .panel-heading { display:grid; grid-template-columns:minmax(0,1fr) auto auto; }
  .roster .panel-heading > span { grid-column:2 / -1; justify-self:end; }
  .roster .panel-heading > .el-input { grid-column:1 / 3; min-width:0; max-width:none; }
  .compact + .roster { margin-top:0; }
}

@media(max-width:1000px) { .paper-layout { grid-template-columns:1fr; } }
@media(max-width:580px) { dl { grid-template-columns: 5em 1fr; } .question { flex-wrap:wrap; gap:8px; } }
</style>

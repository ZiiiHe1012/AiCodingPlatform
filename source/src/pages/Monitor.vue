<script setup lang="ts">
import LoadState from "../components/LoadState.vue";
import PageHeading from "../components/PageHeading.vue";
import { ref, computed, onMounted, onBeforeUnmount } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { formatTime } from "../domain";
import { request } from "../services/api";
import { errorText, showError, type ProcessRecord } from "../services/management";
import Icon from "../components/Icon.vue";

interface Task {
  id: string; kind: ProcessRecord["kind"]; state: string; status: string; stage:string | null; user_id: string;
  problem_id: string; submission_id: string | null; reason: string; retries: number;
  created_at: string; updated_at: string; wait: number;
}
interface Pool { limit:number; available:number; in_use:number; waiting:number }
interface MonitorSnapshot {
  items:Task[]; total:number; updated_at:string; counts:Record<string,number>;
  queued_over_60:number; queued_over_180:number; queued_by_kind:Record<Task["kind"],number>;
  capacity: {code:Pool; model:Pool};
}
const loadError = ref("");
const snapshot = ref<MonitorSnapshot>();
const tasks = ref<Task[]>([]);
const tab = ref("all");
const busy = ref(false);
const selected = ref<ProcessRecord | null>(null);
const detailOpen = ref(false);
const labels = {grade: "提交评测", ai: "Agent 作答", run: "公开测试", full_check: "原仓完整验证"};
const capacityLabels = { code: "代码执行", model: "模型调用" };
const filtered = computed(() => tasks.value.filter(t => tab.value === "all" || t.kind === tab.value));
const counts = computed(() => [
  {name:"当前排队",value:snapshot.value?.counts.queued,icon:"clock"},
  {name:"正在运行",value:snapshot.value?.counts.running,icon:"activity"},
  {name:"系统失败",value:snapshot.value?.counts.failed,icon:"warning"},
  {name:"待人工处理",value:snapshot.value?.counts.review,icon:"list"},
]);
async function refresh() {
  if (busy.value) return;
  busy.value = true;
  loadError.value = "";
  try {
    const data = await request<MonitorSnapshot>("GET", "/admin/tasks");
    tasks.value = data.items;
    snapshot.value = data;
  } catch (e) { loadError.value = errorText(e); } finally { busy.value = false; }
}
async function handle(task:Task) {
  const manual = task.retries >= 2;
  try {
    const {value} = await ElMessageBox.prompt(
      manual ? "请填写转入人工处理的原因" : "请填写重新评测的原因", manual ? "转人工处理" : "重新评测",
      {inputValidator:(v) => !!v.trim() || "必须填写原因"});
    await request("POST", "/admin/tasks/" + encodeURIComponent(task.id) + (manual ? "/manual-review" : "/retry"), {reason:value.trim()});
    await refresh();
    ElMessage.success(manual ? "已转人工处理" : "已重新加入队列");
  } catch (e) { showError(e); }
}
async function detail(task:Task) {
  try {
    selected.value = await request<ProcessRecord>("GET", "/jobs/" + encodeURIComponent(task.id));
    detailOpen.value = true;
  } catch(e) { showError(e); }
}
let interval: ReturnType<typeof setInterval>;
onMounted(() => {
  void refresh();
  interval = setInterval(() => {
    if (!document.hidden && !detailOpen.value && navigator.onLine) void refresh();
  }, 15000);
});
onBeforeUnmount(() => clearInterval(interval));
</script>
<template>
  <PageHeading scene="monitor" compact>
    <h1>运行监控</h1>
    <el-button :loading="busy" @click="refresh"><Icon name="refresh" :size="16"/>刷新</el-button>
  </PageHeading>
  <div v-if="snapshot?.queued_over_60" class="monitor-notice"><Icon name="clock"/>
    <span>{{ snapshot.queued_over_60 }} 个任务已等待超过 60 秒<span v-if="snapshot.queued_over_180">，其中 {{ snapshot.queued_over_180 }} 个超过 180 秒</span></span>
  </div>
  <div class="stats-grid">
    <div v-for="c in counts" :key="c.name" class="stat-card">
      <div class="stat-top"><span>{{ c.name }}</span><Icon :name="c.icon"/></div><div class="stat-number">{{ c.value ?? "—" }}</div>
    </div>
  </div>
  <section v-if="snapshot" class="capacity">
    <h2>平台并发容量</h2>
    <div v-for="(label, key) in capacityLabels" :key="key">
      <div class="capacity-label">
        <span>{{ label }}</span>
        <b>{{ snapshot.capacity[key].in_use }} / {{ snapshot.capacity[key].limit }}</b>
      </div>
      <meter :aria-label="label" :value="snapshot.capacity[key].in_use" :max="snapshot.capacity[key].limit || 1" />
    </div>
  </section>
  <section class="panel">
    <div class="panel-heading">
      <div><h2>最近任务</h2><p v-if="snapshot" class="muted">共 {{ snapshot.total }} 项 · {{ formatTime(snapshot.updated_at) }}</p></div>
      <el-radio-group v-model="tab" class="task-filters" aria-label="任务类型">
        <el-radio-button value="all">全部任务</el-radio-button>
        <el-radio-button v-for="(label, kind) in labels" :key="kind" :value="kind">{{ label }}</el-radio-button>
      </el-radio-group>
    </div>
    <LoadState v-if="!snapshot || loadError" :error="loadError" @retry="refresh" />
    <div v-else class="table-scroll"><table class="stacked-table">
      <thead><tr><th>任务编号</th><th>类型</th><th>学生 / 题目</th><th>最近变更</th><th>状态</th><th>原因</th><th>操作</th></tr></thead>
      <tbody><tr v-for="t in filtered" :key="t.id">
        <td data-label="任务编号" class="mono">{{ t.id }}</td><td data-label="类型">{{ labels[t.kind] }}</td><td data-label="学生 / 题目">{{ t.user_id }} / {{ t.problem_id }}</td>
        <td data-label="最近变更">{{ formatTime(t.updated_at) }}</td><td data-label="状态"><span class="task-status" :class="t.state">{{ t.status }}</span><small v-if="t.state === 'running' && t.stage" class="table-sub">{{ t.stage === 'AI_SCORING' ? '模型调用' : '执行测试' }}</small></td><td data-label="原因">{{ t.reason || '—' }}</td>
        <td data-label="操作"><div class="task-actions"><button class="text-link" @click="detail(t)">过程记录</button>
          <button v-if="t.kind === 'grade' && (t.state === 'failed' || (t.state === 'review' && t.retries < 2))" class="text-link" @click="handle(t)">{{ t.retries >= 2 ? '转人工' : '重评' }}</button>
          <router-link class="text-link" v-if="t.submission_id" :to="'/reports/' + t.submission_id">成绩报告</router-link></div></td>
      </tr></tbody>
    </table><el-empty v-if="!filtered.length" description="暂无任务"/></div>
  </section>
  <el-dialog v-model="detailOpen" title="任务过程记录" width="680px">
    <template v-if="selected"><p>{{ selected.user_id }} · {{ selected.problem_id }} · {{ labels[selected.kind] }}</p>
      <div v-for="(e,i) in selected.events" :key="i" class="audit-line">
        <span>{{ formatTime(e.at) }}</span><b>{{ e.event }}</b><span>{{ e.detail }}</span>
      </div>
      <el-empty v-if="!selected.events.length" description="暂无操作记录"/>
    </template>
  </el-dialog>
</template>

<style scoped>
.stats-grid .stat-card:nth-child(3) { --accent: var(--coral); }
.stats-grid .stat-card:nth-child(4) { --accent: var(--amber); }
.task-status { display: inline-flex; align-items: center; gap: 6px; }
.task-status::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: #90a3be; }
.task-status.done::before { background: var(--mint); }
.task-status.running::before { background: var(--blue); }
.task-status.failed::before { background: var(--coral); }
.task-status.review::before { background: var(--amber); }
.capacity {
  display: grid;
  grid-template-columns: auto 1fr 1fr;
  gap: 24px 5%;
  align-items: center;
  padding: 22px 0;
  margin-bottom: 20px;
  border-block: 1px solid var(--line);
}
.capacity h2 { font-size: 18px; margin: 0; color: var(--ink); }
.capacity-label { display: flex; align-items: center; justify-content: space-between; color: var(--secondary); font-size: 14px; }
.capacity-label b { color: var(--ink); font-variant-numeric: tabular-nums; }
.capacity meter { display: block; width: 100%; height: 13px; margin-top: 5px; }
.capacity meter::-webkit-meter-bar { background: #e9eef8; border: none; }
.capacity meter::-webkit-meter-optimum-value { background: var(--blue); border-radius: 5px; transition: width .25s; }
.capacity > div:last-child meter::-webkit-meter-optimum-value { background: var(--mint); }
.task-actions { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.task-filters { gap: 4px; padding: 3px; background: var(--ice); border-radius: 10px; }
.task-filters :deep(.el-radio-button__inner) {
  border: 0;
  color: var(--secondary);
  background: transparent;
  border-radius: 8px;
  padding: 9px 11px;
  box-shadow: none;
  font-size: 13px;
}
.task-filters :deep(.el-radio-button.is-active .el-radio-button__inner) {
  color: var(--blue);
  background: white;
  box-shadow: 0 1px 5px #1a408e1c;
}
.task-filters :deep(.el-radio-button:not(.is-active) .el-radio-button__inner:hover) { background: #eff4ff; }
@media (max-width: 760px) {
  .capacity { grid-template-columns: 1fr 1fr; gap: 14px 24px; padding: 18px 0; }
  .capacity h2 { grid-column: 1 / -1; font-size: 16px; }
  .capacity-label { font-size: 13px; }
  .task-filters { display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); width: 100%; }
  .task-filters :deep(.el-radio-button__inner) { padding: 10px 3px; width: 100%; font-size: 12px; }
}
</style>

<script setup lang="ts">
import { ref, computed, watch, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { state } from "../store";
import { api, isMock, request } from "../services/api";
import { backend } from "../services/contracts";
import { showError } from "../services/management";
import { aiStrengthLabels, formatAIQuota, formatTime, taskTypes, validateWeights } from "../domain";
import type { AgentStrength, Exam } from "../types";
import Icon from "../components/Icon.vue";
const route = useRoute(),
  router = useRouter(),
  personal = computed(() => route.path === "/mock");
const rooms = state.classes.filter(c => !c.archived && (c.code || isMock));
const stacks = [...new Set(state.problems.map(p => p.stack))];
const draftId = ref("");
const builder = ref<HTMLElement>();
const step = ref(0),
  title = ref(""),
  classId = ref(rooms.find(c => c.id === route.query.room)?.id || rooms[0]?.id || ""),
  range = ref<[Date, Date]>([
    new Date(Date.now() + 3600000),
    new Date(Date.now() + 9000000),
  ]),
  immediate = ref(false),
  limitRoster = ref(false),
  selectedStudents = ref<string[]>([]),
  duration = ref(90),
  bank = ref(""),
  problemSearch = ref(""),
  selectedOnly = ref(false),
  difficulty = ref(""),
  selection = ref<string[]>([]),
  weights = ref<Record<string, number>>({}),
  count = ref(1),
  taskType = ref(""),
  stack = ref(""),
  aiContext = ref<Exam["aiContext"]>("项目文件"),
  aiStrength = ref<AgentStrength>("high"),
  deliverables = ref(["项目代码与测试", "变更说明", "AI 协作与验证记录"]),
  model = ref(""),
  aiAvailable = ref(false),
  requests = ref(40),
  tokens = ref(60000),
  unlimitedCalls = ref(!personal.value),
  unlimitedTokens = ref(!personal.value),
  board = ref(false),
  publicBoard = ref(false),
  busy = ref(false),
  mode = ref("手动选题");
const requestLimit = computed(() => !personal.value && unlimitedCalls.value ? 0 : requests.value);
const tokenLimit = computed(() => !personal.value && unlimitedTokens.value ? 0 : tokens.value);
const maySetStrength = computed(() => state.role === "teacher" || state.role === "admin");
const classroom = computed(() => state.classes.find(c => c.id === classId.value));
watch(step, () => {
  builder.value?.scrollIntoView({ block: "start" });
  builder.value?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
}, { flush: "post" });
watch(classId, () => { selectedStudents.value = []; }, { flush: "sync" });
onMounted(async () => {
  if (isMock) return;
  try {
    const policy = await request<{model:string; strength: AgentStrength; available:boolean}>("GET","/settings/ai/status");
    model.value = policy.model;
    aiAvailable.value = policy.available;
    aiStrength.value = policy.strength;
  } catch (error) { showError(error); }
  if (!route.query.draft || personal.value) return;
  try {
    const paper = await backend.exams.detail(String(route.query.draft));
    if (paper.status !== "草稿" || !paper.canManage) throw new Error("当前考试无法编辑");
    draftId.value = paper.id;
    title.value = paper.title;
    classId.value = rooms.find(c => c.id === paper.classId)?.id || "";
    immediate.value = !!paper.durationMinutes;
    if (paper.durationMinutes) duration.value = paper.durationMinutes;
    else range.value = [new Date(paper.start), new Date(paper.end)];
    limitRoster.value = !!paper.selectedParticipants;
    selectedStudents.value = paper.selectedParticipants || [];
    selection.value = paper.problemIds.filter(id => lookup.value.has(id));
    if (selection.value.length !== paper.problemIds.length) ElMessage.warning("有题目已下架，请重新选题并核对权重");
    weights.value = Object.fromEntries(paper.problemIds.map((id,i) => [id,paper.weights[i]]));
    unlimitedCalls.value = paper.requests === 0;
    unlimitedTokens.value = paper.tokens === 0;
    if (!unlimitedCalls.value) requests.value = paper.requests;
    if (!unlimitedTokens.value) tokens.value = paper.tokens;
    aiContext.value = paper.aiContext;
    aiStrength.value = paper.aiStrength || "high";
    deliverables.value = paper.deliverables;
    board.value = paper.leaderboard;
    publicBoard.value = !!paper.publicLeaderboard;
  } catch (error) {
    showError(error);
    await router.replace("/exams");
  }
});
const selectedIds = computed(() => new Set(selection.value));
const lookup = computed(() => new Map(state.problems.map(p => [p.id, p])));
const query = computed(() => problemSearch.value.trim().toLowerCase());
const available = computed(() =>
  state.problems.filter(
    (p) =>
      p.status === "已发布" &&
      (!query.value || p.id.toLowerCase().includes(query.value) || p.title.toLowerCase().includes(query.value)) &&
      (!bank.value || p.bank === bank.value) &&
      (!difficulty.value || p.difficulty === difficulty.value) &&
      (!taskType.value || p.type === taskType.value) &&
      (!stack.value || p.stack === stack.value) &&
      (!personal.value || p.bank !== "内置题库"),
  ),
);
const chosen = computed(() => selection.value.map(id => lookup.value.get(id)!));
const displayedProblems = computed(() => selectedOnly.value ? chosen.value : available.value);
const totalWeight = computed(() =>
  selection.value.reduce((s, id) => s + (weights.value[id] || 0), 0),
);
function toggle(id: string) {
  if (selectedIds.value.has(id)) {
    selection.value = selection.value.filter((x) => x !== id);
    if (!selection.value.length) selectedOnly.value = false;
  } else if (selection.value.length === 20) {
    return ElMessage.warning("每场考试最多选择 20 道题");
  } else selection.value.push(id);
  balance();
}
function balance() {
  const n = selection.value.length;
  if (!n) return;
  const base = Math.floor(100 / n);
  const remainder = 100 % n;
  selection.value.forEach((id, i) => {
    weights.value[id] = base + (i < remainder ? 1 : 0);
  });
}
function draw() {
  if (available.value.length < count.value)
    return ElMessage.warning(
      `符合条件的题目仅 ${available.value.length} 道，无法抽取 ${count.value} 道`,
    );
  selectedOnly.value = false;
  const pool = [...available.value];
  selection.value = Array.from({ length: count.value }, () =>
    pool.splice(Math.floor(Math.random() * pool.length), 1)[0].id);
  balance();
  ElMessage.success("已重新抽取不重复题目");
}
function next() {
  if (step.value === 0) {
    if (!title.value.trim()) return ElMessage.warning("请填写考试名称");
    if (!personal.value && !classId.value)
      return ElMessage.warning("请选择未归档班级");
    if (!personal.value && limitRoster.value && !selectedStudents.value.length)
      return ElMessage.warning("请选择参加考试的学生");
    if (
      !personal.value && !immediate.value &&
      (!range.value?.[0] || !range.value[1] ||
        range.value[1].getTime() <= Date.now() ||
        range.value[1] <= range.value[0])
    )
      return ElMessage.warning("请选择未来有效的起止时间");
    const maxMinutes = personal.value ? 300 : 1440;
    if ((personal.value || immediate.value) &&
        (!Number.isInteger(duration.value) || duration.value < 1 || duration.value > maxMinutes))
      return ElMessage.warning(`时长须为 1–${maxMinutes} 分钟的整数`);
  }
  if (
    step.value === 1 &&
    (!selection.value.length ||
      !validateWeights(selection.value.map((id) => weights.value[id])))
  )
    return ElMessage.warning("请选择题目，每题权重大于 0 且合计 100%");
  if (step.value === 1 &&
      ((personal.value || !unlimitedCalls.value) && (!Number.isSafeInteger(requests.value) || requests.value < 1) ||
       (personal.value || !unlimitedTokens.value) && (!Number.isSafeInteger(tokens.value) || tokens.value < 1)))
    return ElMessage.warning("请填写正整数额度或选择无上限");
  step.value++;
}
async function publish(asDraft = false) {
  if (busy.value) return;
  if (!validateWeights(selection.value.map((id) => weights.value[id])))
    return ElMessage.warning("请检查题目权重");
  busy.value = true;
  try {
    const start = personal.value || immediate.value ? new Date() : range.value[0],
      end = personal.value || immediate.value
        ? new Date(start.getTime() + duration.value * 60000)
        : range.value[1];
    const exam: Exam = {
      id: "exam-" + Date.now(),
      title: title.value.trim(),
      className: personal.value
        ? "个人模拟 · 仅自己可见"
        : state.classes.find((c) => c.id === classId.value)!.name,
      start: start.toISOString(),
      end: end.toISOString(),
      durationMinutes: !personal.value && immediate.value ? duration.value : null,
      status: personal.value ? "进行中" : asDraft ? "草稿" : "已发布",
      classId: personal.value ? undefined : classId.value,
      problemIds: [...selection.value],
      weights: selection.value.map((id) => weights.value[id]),
      model: model.value || "course-coder-v1",
      aiContext: aiContext.value,
      aiMode: maySetStrength.value && aiStrength.value === "low" ? "仅分析建议" : "对话与代码建议",
      ...(maySetStrength.value ? { aiStrength: aiStrength.value } : {}),

      deliverables: [...deliverables.value],
      requests: requestLimit.value,
      tokens: tokenLimit.value,
      personal: personal.value,
      leaderboard: !personal.value && board.value,
      publicLeaderboard: !personal.value && board.value && publicBoard.value,
      published: false,
      selectedParticipants: !personal.value && limitRoster.value ? [...selectedStudents.value] : undefined,
    };
    if (isMock) {
      exam.snapshots = JSON.parse(JSON.stringify(chosen.value));
      exam.participantIds = classroom.value?.members.map(m => m.id);
    }
    if (draftId.value) {
      exam.id = draftId.value;
      await request("PATCH", "/exams/" + exam.id, { ...exam, selectedParticipants: exam.selectedParticipants ?? null });
      if (!asDraft) await backend.exams.publish(exam.id);
    } else {
      await api.createExam(exam);
    }
    ElMessage.success(asDraft ? "草稿已保存" : personal.value ? "模拟考试已创建" : "考试已发布");
    await router.push("/exams/" + exam.id);
  } catch (e) {
    ElMessage.error((e as Error).message);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="page-heading">
    <div>
      <h1>{{ personal ? "创建个人模拟" : draftId ? "编辑考试草稿" : "组卷与考试发布" }}</h1>
    </div>
    <el-button @click="router.push('/exams')">取消</el-button>
  </div>
  <el-empty v-if="!personal && !rooms.length" description="先创建一个班级">
    <el-button type="primary" @click="router.push('/classes?new=1')">创建班级</el-button>
  </el-empty>
  <section v-else class="panel builder-panel" ref="builder">
    <el-steps :active="step" finish-status="success" align-center
      ><el-step title="基本信息" />
      <el-step title="选题与 AI 规则" />
      <el-step title="预览与发布" /></el-steps>
    <div class="builder-body">
      <template v-if="step === 0"
        ><div class="section-intro">
          <h2 tabindex="-1">设置{{ personal ? "模拟" : "考试" }}基本信息</h2>
        </div>
        <el-form label-position="top" class="builder-form"
          ><el-form-item label="考试名称 *"
            ><el-input
              v-model="title"
              maxlength="80"
              placeholder="例如：AI Coding · 项目迭代测评" /></el-form-item
          ><el-form-item v-if="!personal" label="目标班级 *"
            ><el-select v-model="classId" placeholder="选择班级"
              ><el-option
                v-for="c in rooms"
                :key="c.id"
                :label="c.name"
                :value="c.id" /></el-select></el-form-item
          ><el-form-item v-if="!personal" label="参加考生">
            <el-checkbox v-model="limitRoster">仅指定学生参加</el-checkbox>
            <el-select v-if="limitRoster" v-model="selectedStudents" multiple filterable placeholder="选择班级成员">
              <el-option v-for="member in classroom?.members" :key="member.id" :value="member.id" :label="member.name" />
            </el-select>
          </el-form-item><el-form-item v-if="!personal" label="考试时间（北京时间） *"
            ><el-checkbox v-model="immediate">发布后立即开始</el-checkbox>
            <div v-if="!immediate" class="exam-period">
              <el-date-picker v-model="range[0]" type="datetime" :clearable="false"
                aria-label="开始时间" placeholder="开始时间" format="YYYY-MM-DD HH:mm" />
              <span>至</span>
              <el-date-picker v-model="range[1]" type="datetime" :clearable="false"
                aria-label="截止时间" placeholder="截止时间" format="YYYY-MM-DD HH:mm" />
            </div></el-form-item
          ><el-form-item v-if="personal || immediate" :label="personal ? '模拟时长（分钟）' : '考试时长（分钟）'"
            ><el-input-number v-model="duration" :min="1" :max="personal ? 300 : 1440" :step="personal ? 15 : 5" :precision="0"
          /></el-form-item> </el-form
      ></template>
      <template v-if="step === 1"
        ><div class="section-intro">
          <h2 tabindex="-1">选题与权重</h2>
          <p>
            已选择 {{ selection.length }} 道题目 · 总权重
            <b :class="totalWeight === 100 ? 'positive' : 'danger'"
              >{{ totalWeight }}%</b
            >
          </p>
        </div>
        <div class="problem-tools">
          <el-input v-model="problemSearch" :disabled="selectedOnly" clearable placeholder="搜索题号或题目" aria-label="搜索题号或题目">
            <template #prefix><Icon name="search" :size="15" /></template>
          </el-input>
          <el-button :disabled="!selection.length" :aria-pressed="selectedOnly" @click="selectedOnly = !selectedOnly">
            {{ selectedOnly ? "全部题目" : "只看已选" }}
          </el-button>
          <el-button v-if="selection.length > 1" @click="balance">均分权重</el-button>
        </div>
        <div v-show="!selectedOnly" class="filter-row">
          <el-select v-model="bank" placeholder="全部可用题库" clearable
            ><el-option
              v-if="!personal"
              label="内置题库"
              value="内置题库" /><el-option
              v-for="b in state.banks"
              :key="b"
              :value="b" /></el-select
          ><el-select v-model="difficulty" placeholder="全部难度" clearable
            ><el-option
              v-for="d in ['简单', '中等', '困难']"
              :key="d"
              :value="d" /></el-select
          ><el-select v-model="taskType" placeholder="任务类型" clearable
            ><el-option v-for="t in taskTypes" :key="t" :value="t" /></el-select
          ><el-select v-model="stack" placeholder="技术栈" clearable
            ><el-option v-for="s in stacks" :key="s" :value="s" /></el-select
          ><el-radio-group v-model="mode"
            ><el-radio-button value="手动选题">手动选题</el-radio-button
            ><el-radio-button value="随机抽题"
              >随机抽题</el-radio-button
            ></el-radio-group
          ><template v-if="mode === '随机抽题'"
            ><el-input-number
              v-model="count"
              :min="1"
              :max="20"
              style="width: 120px"
            /><el-button @click="draw">重新抽题</el-button></template
          >
        </div>
        <div class="selection-table">
          <table>
            <thead>
              <tr>
                <th>选择</th>
                <th>题目 / 版本</th>
                <th>题型</th>
                <th>难度</th>
                <th>题目权重</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in displayedProblems" :key="p.id">
                <td>
                  <el-checkbox
                    :model-value="selectedIds.has(p.id)"
                    :aria-label="'选择' + p.title"
                    @change="toggle(p.id)"
                  />
                </td>
                <td>
                  <b>{{ p.title }}</b
                  ><small class="table-sub"
                    >{{ p.id }} · {{ p.version }} · {{ p.stack }} · {{ p.duration }} 分钟</small
                  >
                </td>
                <td>{{ p.type }}</td>
                <td>{{ p.difficulty }}</td>
                <td>
                  <el-input-number
                    v-if="selectedIds.has(p.id)"
                    v-model="weights[p.id]"
                    :aria-label="p.id + ' 题目权重'"
                    :min="1"
                    :max="100"
                    size="small"
                  />
                  <span v-if="selectedIds.has(p.id)">%</span
                  ><span v-else>—</span>
                </td>
              </tr>
            </tbody>
          </table>
          <el-empty
            v-if="!displayedProblems.length"
            :description="personal ? '暂无符合条件的私有题目' : '暂无匹配题目'"
            ><el-button @click="router.push('/banks')"
              >前往题库管理创建</el-button
            ></el-empty
          >
        </div>
        <div class="divider" />
        <div class="selection-duration">
          已选项目建议用时：{{ chosen.reduce((n, p) => n + p.duration, 0) }}
          分钟
        </div>
        <h3>统一 AI 条件</h3>
        <div class="form-three-columns">
          <label
            >平台模型<el-input :model-value="aiAvailable ? model : '暂不可用'" readonly /></label
          >
          <div class="quota-field">
            <span>AI调用次数</span>
            <div>
              <el-input-number v-if="personal || !unlimitedCalls" v-model="requests"
                aria-label="AI调用次数上限" :min="1" :max="personal ? 500 : Number.MAX_SAFE_INTEGER" :controls="false" />
              <el-checkbox v-if="!personal" v-model="unlimitedCalls" aria-label="调用次数无上限">无上限</el-checkbox>
            </div>
          </div>
          <div class="quota-field">
            <span>累计Token</span>
            <div>
              <el-input-number v-if="personal || !unlimitedTokens" v-model="tokens"
                aria-label="累计Token上限" :min="personal ? 1000 : 1" :max="personal ? 2000000 : Number.MAX_SAFE_INTEGER"
                :step="1000" :controls="false" />
              <el-checkbox v-if="!personal" v-model="unlimitedTokens" aria-label="Token无上限">无上限</el-checkbox>
            </div>
          </div>
        </div>
        <div class="form-two-columns project-field">
          <label
            >AI 上下文范围<el-select v-model="aiContext"
              ><el-option value="项目文件" /><el-option
                value="当前文件" /></el-select></label
          ><label v-if="maySetStrength">本场 AI 强度上限
            <el-select v-model="aiStrength" aria-label="本场 AI 强度上限">
              <el-option v-for="(label, value) in aiStrengthLabels" :key="value" :label="label" :value="value" />
            </el-select>
          </label>
        </div>
        <h3 class="project-field">交付要求</h3>
        <el-checkbox-group v-model="deliverables"
          ><el-checkbox value="项目代码与测试" disabled
            >项目代码与测试</el-checkbox
          ><el-checkbox value="变更说明">变更说明</el-checkbox
          ><el-checkbox value="AI 协作与验证记录"
            >AI 协作与验证记录</el-checkbox
          ></el-checkbox-group
        >
      </template>
      <template v-if="step === 2"
        >
        <div class="publish-summary">
          <h2 tabindex="-1">{{ title }}</h2>
          <p>
            {{
              personal
                ? "个人模拟 · 仅自己可见"
                : state.classes.find((c) => c.id === classId)?.name
            }}
          </p>
          <p v-if="!personal">
            <template v-if="immediate">发布后立即开始 · {{ duration }} 分钟</template>
            <template v-else>{{ formatTime(range[0].toISOString()) }} — {{ formatTime(range[1].toISOString()) }}</template>
            · {{ limitRoster ? selectedStudents.length : classroom?.members.length }} 人
          </p>
          <p v-else>{{ duration }} 分钟</p>
          <div v-for="(p, i) in chosen" :key="p.id" class="publish-problem">
            <span>{{ String(i + 1).padStart(2, "0") }}</span
            ><b>{{ p.title }}</b
            ><small>{{ p.version }}</small
            ><strong>{{ weights[p.id] }}%</strong>
          </div>
          <div class="summary-rule">
            <Icon name="sparkles" />{{ aiAvailable ? model : "AI 暂不可用" }} · {{ formatAIQuota(requestLimit, tokenLimit) }} · {{ aiContext }} · {{ maySetStrength ? aiStrengthLabels[aiStrength] : "使用平台 AI 强度" }}
          </div>
          <p>交付物：{{ deliverables.join("、") }}</p>
        </div>
        <template v-if="!personal"
          ><el-form label-position="top"
            ><el-form-item label="班级排行榜"
              ><el-switch v-model="board" /><span class="muted switch-label"
                >仅在考试结束且成绩发布后开放</span
              ></el-form-item>
              <el-form-item v-if="board"><el-checkbox v-model="publicBoard">平台公开匿名榜</el-checkbox>
              </el-form-item></el-form
          ></template
        >
      </template>
    </div>
    <div class="builder-footer">
      <el-button :disabled="step === 0" @click="step--">上一步</el-button
      ><span class="muted tiny">{{ step + 1 }} / 3</span
      ><el-button v-if="step < 2" type="primary" @click="next"
        >下一步 <Icon name="arrow" :size="16" /></el-button
      ><div v-else class="button-row">
        <el-button v-if="!personal && !isMock" :disabled="busy" @click="publish(true)">保存草稿</el-button>
        <el-button type="primary" :loading="busy" @click="publish(false)">{{ personal ? "创建模拟考试" : "确认发布考试" }}</el-button>
      </div>
    </div>
  </section>
</template>
<style scoped>
.exam-period { display: flex; gap: 10px; align-items: center; width: 100%; color: var(--muted); }
.exam-period :deep(.el-date-editor) { width: 100%; min-width: 0; }
.problem-tools { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.problem-tools .el-input { flex: 1 1 200px; max-width: 350px; }
.problem-tools button[aria-pressed="true"] { color: var(--accent); background: var(--tint); }
.builder-panel { scroll-margin-top: 16px; }
.builder-footer { position: sticky; bottom: 0; background: white; z-index: 3; border-radius: 0 0 15px 15px; }
.selection-table th { position: sticky; top: 0; background: var(--surface); z-index: 2; }
.selection-table td:last-child { white-space: nowrap; }
.selection-table tr:has(.is-checked) { background: #f1faf6; }
@media (max-width: 760px) {
  .exam-period { display: grid; grid-template-columns: minmax(0, 1fr); gap: 0; }
  .exam-period > span { text-align: center; line-height: 23px; }
  .selection-table :is(table,tbody) { display: block; }
  .selection-table thead { position: absolute; clip-path: inset(50%); width: 1px; height: 1px; overflow: hidden; }
  .selection-table tr { display: grid; grid-template-columns: auto 1fr auto; gap: 6px 10px; padding: 12px; border-bottom: 1px solid var(--line); }
  .selection-table td { padding: 0; border: 0; min-width: 0; font-size: 12px; }
  .selection-table td:nth-child(2) { grid-column: span 2; overflow-wrap: anywhere; font-size: 13px; }
  .selection-table td:nth-child(3) { grid-column: 2; }
  .selection-table td:last-child { grid-column: 2 / -1; }
  .selection-table td:last-child:not(:has(.el-input-number)) { display: none; }
  .selection-table td:last-child::before { content: "权重 "; }
  .builder-footer { flex-wrap: wrap; gap: 8px; }
  .builder-footer .tiny { display: none; }
  .builder-footer .el-button { padding-inline: 10px; }
  .problem-tools .el-input { max-width: none; flex-basis: 100%; }
  .selection-table { max-height: 52dvh; }
  .builder-footer .button-row { margin-left: auto; }
}

.quota-field { min-width: 0; color: #738199; font-size: 14px; }
.quota-field > div { display: flex; align-items: center; gap: 12px; margin-top: 10px; }
.quota-field .el-input-number { flex: 1; min-width: 0; }
</style>

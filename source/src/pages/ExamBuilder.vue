<script setup lang="ts">
import PageHeading from "../components/PageHeading.vue";
import { ref, computed, watch, onMounted, nextTick } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { state } from "../store";
import { api, isMock, request } from "../services/api";
import { backend } from "../services/contracts";
import { showError } from "../services/management";
import { aiStrengthLabels, formatAIQuota, formatTime, validateWeights } from "../domain";
import type { AgentStrength, Exam } from "../types";
import { taskTypes } from "../data";
import Icon from "../components/Icon.vue";
const route = useRoute(),
  router = useRouter(),
  personal = computed(() => route.path === "/mock");
const rooms = state.classes.filter(c => !c.archived && (c.code || isMock));
const stacks = [...new Set(state.problems.map(p => p.stack))];
const draftId = ref("");
const manualWeights = new Set<string>();
const listOpen = ref(false);
const selectedList = ref<HTMLElement>();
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
    selection.value = paper.problemIds.filter(id => state.problems.some(p => p.id === id));
    if (selection.value.length !== paper.problemIds.length) ElMessage.warning("有题目已下架，请重新选题并核对权重");
    paper.problemIds.forEach(id => manualWeights.add(id));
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
const available = computed(() =>
  state.problems.filter(
    (p) =>
      p.status === "已发布" &&
      (!bank.value || p.bank === bank.value) &&
      (!difficulty.value || p.difficulty === difficulty.value) &&
      (!taskType.value || p.type === taskType.value) &&
      (!stack.value || p.stack === stack.value) &&
      (!personal.value || p.bank !== "内置题库"),
  ),
);
const chosen = computed(() =>
  selection.value.map((id) => state.problems.find((p) => p.id === id)!),
);
const totalWeight = computed(() =>
  selection.value.reduce((s, id) => s + (weights.value[id] || 0), 0),
);
function showSelection(open: boolean) {
  listOpen.value = open;
  if (open) nextTick(() => selectedList.value?.scrollIntoView({ block: "center" }));
}
function toggle(id: string) {
  if (selection.value.includes(id)) {
    selection.value = selection.value.filter((x) => x !== id);
  } else if (selection.value.length === 20) {
    return ElMessage.warning("每场考试最多选择 20 道题");
  } else selection.value.push(id);
  balance();
}
function balance() {
  const automatic = selection.value.filter(id => !manualWeights.has(id));
  if (!automatic.length) return;
  const assigned = selection.value.reduce((sum, id) =>
    sum + (manualWeights.has(id) ? weights.value[id] || 0 : 0), 0);
  const remaining = Math.max(100 - assigned, automatic.length);
  const share = Math.floor(remaining / automatic.length);
  automatic.forEach((id, i) => {
    weights.value[id] = i === automatic.length - 1 ? remaining - share * i : share;
  });
}
function draw() {
  if (available.value.length < count.value)
    return ElMessage.warning(
      `符合条件的题目仅 ${available.value.length} 道，无法抽取 ${count.value} 道`,
    );
  manualWeights.clear();
  const pool = [...available.value];
  selection.value = Array.from({ length: count.value }, () =>
    pool.splice(Math.floor(Math.random() * pool.length), 1)[0].id);
  balance();
  ElMessage.success("已重新抽取不重复题目");
}
function warn(field: string, message: string) {
  const control = document.getElementById(field);
  control?.scrollIntoView({ block: "center" });
  const target = control?.querySelector<HTMLElement>(".el-input-number input, .el-select input, .el-date-editor input") ||
    control?.querySelector<HTMLElement>("input:not(:disabled), button:not(:disabled)");
  target?.focus({ preventScroll: true });
  ElMessage.warning(message);
}
watch(step, () => window.scrollTo(0, 0), { flush: "post" });
function next() {
  if (step.value === 0) {
    if (!title.value.trim()) return warn("paper-title", "请填写考试名称");
    if (!personal.value && !classId.value)
      return warn("paper-class", "请选择未归档班级");
    if (!personal.value && limitRoster.value && !selectedStudents.value.length)
      return warn("paper-roster", "请选择参加考试的学生");
    if (
      !personal.value && !immediate.value &&
      (!range.value?.[0] || !range.value[1] ||
        range.value[1].getTime() <= Date.now() ||
        range.value[1] <= range.value[0])
    )
      return warn("paper-time", "请选择未来有效的起止时间");
    const maxMinutes = personal.value ? 300 : 1440;
    if ((personal.value || immediate.value) &&
        (!Number.isInteger(duration.value) || duration.value < 1 || duration.value > maxMinutes))
      return warn("paper-duration", `时长须为 1–${maxMinutes} 分钟的整数`);
  }
  if (
    step.value === 1 &&
    (!selection.value.length ||
      !validateWeights(selection.value.map((id) => weights.value[id])))
  ) {
    if (selection.value.length && !selectedList.value?.offsetWidth) listOpen.value = true;
    return nextTick(() => warn(selection.value.length ? "paper-selected" : "paper-weights", "请选择题目，每题权重大于 0 且合计 100%"));
  }
  if (step.value === 1 &&
      ((personal.value || !unlimitedCalls.value) && (!Number.isSafeInteger(requests.value) || requests.value < 1) ||
       (personal.value || !unlimitedTokens.value) && (!Number.isSafeInteger(tokens.value) || tokens.value < 1)))
    return warn("paper-ai", "请填写正整数额度或选择无上限");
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
      await request("PATCH", "/exams/" + exam.id + "?view=summary", { ...exam, selectedParticipants: exam.selectedParticipants ?? null });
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
  <PageHeading scene="pencil" compact>
    <div>
      <h1>{{ personal ? "创建个人模拟" : draftId ? "编辑考试草稿" : "组卷与考试发布" }}</h1>
    </div>
    <el-button @click="router.push('/exams')">取消</el-button>
  </PageHeading>
  <el-empty v-if="!personal && !rooms.length" description="先创建一个班级">
    <el-button type="primary" @click="router.push('/classes?new=1')">创建班级</el-button>
  </el-empty>
  <el-empty v-else-if="personal && !state.problems.some(p => p.status === '已发布' && p.bank !== '内置题库')"
    description="个人模拟需要至少一道已发布的自建或班级共享题目">
    <el-button type="primary" @click="router.push('/banks')">前往我的题库</el-button>
  </el-empty>
  <section v-else class="panel builder-panel">
    <el-steps :active="step" finish-status="success" align-center>
      <el-step title="基本信息" />
      <el-step title="选题与 AI 规则" />
      <el-step title="预览与发布" />
    </el-steps>
    <div class="builder-body">
      <template v-if="step === 0"
        ><div class="section-intro">
          <h2>设置{{ personal ? "模拟" : "考试" }}基本信息</h2>
        </div>
        <el-form label-position="top" class="builder-form"
          ><el-form-item id="paper-title" label="考试名称 *"
            ><el-input
              v-model="title"
              maxlength="80"
              placeholder="例如：AI Coding · 项目迭代测评" /></el-form-item
          ><el-form-item v-if="!personal" id="paper-class" label="目标班级 *"
            ><el-select v-model="classId" placeholder="选择班级"
              ><el-option
                v-for="c in rooms"
                :key="c.id"
                :label="c.name"
                :value="c.id" /></el-select></el-form-item
          ><el-form-item v-if="!personal" id="paper-roster" label="参加考生">
            <el-checkbox v-model="limitRoster">仅指定学生参加</el-checkbox>
            <el-select v-if="limitRoster" v-model="selectedStudents" multiple filterable placeholder="选择班级成员">
              <el-option v-for="member in classroom?.members" :key="member.id" :value="member.id" :label="member.name" />
            </el-select>
          </el-form-item><el-form-item v-if="!personal" id="paper-time" label="考试时间（北京时间） *"
            ><el-checkbox v-model="immediate">发布后立即开始</el-checkbox>
            <el-date-picker v-if="!immediate"
              v-model="range"
              :clearable="false" type="datetimerange"
              start-placeholder="开始时间"
              end-placeholder="截止时间"
              format="YYYY-MM-DD HH:mm" /></el-form-item
          ><el-form-item v-if="personal || immediate" id="paper-duration" :label="personal ? '模拟时长（分钟）' : '考试时长（分钟）'"
            ><el-input-number v-model="duration" :min="1" :max="personal ? 300 : 1440" :step="personal ? 15 : 5" :precision="0"
          /></el-form-item> </el-form
      ></template>
      <template v-if="step === 1"
        ><div class="section-intro">
          <h2>选择题目，设定统一规则</h2>
        </div>
        <div class="filter-row">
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
        <div id="paper-weights" class="paper-choices">
          <div class="selection-table">
            <table>
              <thead>
                <tr>
                  <th>选择</th>
                  <th>题目 / 版本</th>
                  <th>题型</th>
                  <th>难度</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="p in available" :key="p.id">
                  <td>
                    <el-checkbox
                      :model-value="selection.includes(p.id)"
                      :aria-label="'选择' + p.title"
                      @change="toggle(p.id)"
                    />
                  </td>
                  <td>
                    <b>{{ p.title }}</b
                    ><small class="table-sub"
                      >{{ p.stack }} · {{ p.duration }} 分钟</small
                    >
                  </td>
                  <td>{{ p.type }}</td>
                  <td><span class="difficulty" :data-level="p.difficulty">{{ p.difficulty }}</span></td>
                </tr>
              </tbody>
            </table>
            <el-empty
              v-if="!available.length"
              :description="personal ? '暂无符合条件的私有题目' : '暂无匹配题目'"
              ><el-button @click="router.push('/banks')"
                >前往题库管理创建</el-button
              ></el-empty
            >
          </div>
          <aside id="paper-selected" ref="selectedList" class="selected-list" :class="{ open: listOpen }" aria-label="已选题目">
            <h3>已选题目 · {{ chosen.length }}</h3>
            <div v-for="(p, i) in chosen" :key="p.id" class="selected-problem">
              <span class="mono">{{ i + 1 }}</span>
              <div>
                <b>{{ p.title }}</b>
                <div class="selected-weight">
                  {{ p.duration }} 分钟
                  <el-input-number v-model="weights[p.id]" :min="1" :max="100" size="small"
                    :aria-label="p.title + '的权重'" @change="manualWeights.add(p.id)" />%
                </div>
              </div>
              <button class="icon-btn" :aria-label="'移除' + p.title" @click="toggle(p.id)">
                <Icon name="close" :size="15" />
              </button>
            </div>
          </aside>
        </div>
        <div class="divider" />
        <h3>统一 AI 条件</h3>
        <div id="paper-ai" class="form-three-columns">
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
          <h2>{{ title }}</h2>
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
            ><small class="mono">{{ p.version }}</small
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
      ><div v-if="step === 1" class="weight-summary" aria-live="polite">
        <span class="selection-count">已选择 {{ selection.length }} 道题目</span>
        <button class="text-link selection-toggle" :aria-expanded="listOpen" aria-controls="paper-selected"
          @click="showSelection(!listOpen)">已选择 {{ selection.length }} 道题目<Icon name="down" :size="14" /></button>
        · 建议 {{ chosen.reduce((n, p) => n + p.duration, 0) }} 分钟
        <b :class="totalWeight === 100 ? 'positive' : 'danger'">总权重 {{ totalWeight }}%<template v-if="selection.length && totalWeight !== 100"> · {{ totalWeight > 100 ? '超出' : '还差' }} {{ Math.abs(totalWeight - 100) }}%</template></b>
      </div><span v-else class="muted tiny">{{ step + 1 }} / 3</span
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
.page-main .builder-panel:has(.paper-choices) { max-width: 1160px; }
.builder-panel { container-type: inline-size; }
.paper-choices { display: grid; grid-template-columns: minmax(0, 1fr) minmax(300px, 32%); gap: 26px; margin-top: 20px; }
.selection-table { margin-top: 0; }
.selected-list { max-height: 430px; overflow: auto; overscroll-behavior: contain; scroll-padding-top: 48px; }
.selected-list h3 { position: sticky; top: 0; margin: 0; padding: 11px 0; background: white; z-index: 2; }
.selected-problem { display: grid; grid-template-columns: 20px minmax(0, 1fr) auto; gap: 6px; padding: 12px 0; border-top: 1px solid var(--line); }
.selected-problem .mono { color: var(--blue); }
.selected-problem b { color: var(--ink); line-height: 1.55; font-size: 14px; }
.selected-weight { display: flex; align-items: center; gap: 6px; margin-top: 7px; color: var(--secondary); font-size: 13px; flex-wrap: wrap; }
.selected-weight .el-input-number { margin-left: auto; width: 106px; }
.selection-toggle { display: none; }
@container (max-width: 768px) {
  .paper-choices { grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .selected-list { display: none; }
  .selected-list.open { display: block; order: -1; max-height: min(410px, 45dvh); }
  .selection-count { display: none; }
  .selection-toggle { display: inline-flex; font-size: 13px; min-height: 32px; }
  .selection-toggle[aria-expanded="true"] svg { transform: rotate(180deg); }
}
.weight-summary { font-size: 13px; color: var(--secondary); font-variant-numeric: tabular-nums; }
.weight-summary b { display: inline-block; margin-inline-start: 10px; }
@media (max-width: 760px) {
  .weight-summary { order: -1; width: 100%; text-align: center; }
  .builder-panel .builder-footer { padding: 9px 0; gap: 7px; }
}
.quota-field { min-width: 0; color: #738199; font-size: 14px; }
.quota-field > div { display: flex; align-items: center; gap: 12px; margin-top: 10px; }
.quota-field .el-input-number { flex: 1; min-width: 0; }
</style>

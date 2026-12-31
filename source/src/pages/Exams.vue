<script setup lang="ts">
import PageHeading from "../components/PageHeading.vue";
import { computed, toRefs } from "vue";
import { useListView } from "../listView";
import { examOverviewPath } from "../workspaceWindow";
import { useRouter, useRoute } from "vue-router";
import type { Exam } from "../types";
import { state } from "../store";
import { formatAIQuota, formatTime } from "../domain";
import Icon from "../components/Icon.vue";
const router = useRouter(),
  route = useRoute();
const { view } = useListView("exams", { filter: "全部考试" }, undefined, String(route.query.room || ""));
const { filter } = toRefs(view);
const month = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "numeric" });
const day = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", day: "2-digit" });
const staff = computed(() => state.role !== "student");
const tabs = staff.value ? ["全部考试","草稿","已发布","进行中","已结束"] : ["全部考试","待参加","已结束","个人模拟"];
if (!tabs.includes(filter.value)) filter.value = tabs[0];
function detail(id: string) {
  return { path: "/exams/" + id, query: { room: route.query.room } };
}
function priority(e: Exam) {
  if (!e.receipt && e.status === "进行中") return 0;
  if (!e.receipt && e.status === "已发布") return 1;
  return e.receipt && !e.published ? 2 : 3;
}
function action(e: Exam) {
  if (e.canManage && !e.personal) return "查看详情";
  if (e.receipt) return e.published ? "查看成绩" : "查看回执";
  if (e.status === "进行中") return e.resumeProblemId ? "继续作答" : "进入考试";
  return e.status === "已发布" ? "查看安排" : "查看详情";
}
const exams = computed(() => {
  const list = state.exams.filter(e => {
    if (route.query.room && e.classId !== route.query.room) return false;
    if (filter.value === "全部考试") return true;
    if (filter.value === "个人模拟") return e.personal;
    if (filter.value === "待参加") return !e.receipt && ["进行中","已发布"].includes(e.status);
    if (filter.value === "已结束") return !!e.receipt || ["成绩已发布","已结束"].includes(e.status);
    return e.status === filter.value;
  });
  if (staff.value) return list;
  return list.sort((a, b) => priority(a) - priority(b) ||
    (priority(a) === 0 ? Date.parse(a.end) - Date.parse(b.end) :
     priority(a) === 1 ? Date.parse(a.start) - Date.parse(b.start) :
     Date.parse(b.end) - Date.parse(a.end)));
});
</script>
<template>
  <PageHeading scene="calendar">
    <div>
      <h1>考试中心</h1>
      <RouterLink v-if="route.query.room" class="text-link" to="/exams">查看全部班级</RouterLink>
    </div>
    <el-button
      v-if="state.role !== 'student'"
      type="primary"
      @click="router.push('/exams/new')"
      ><Icon name="plus" :size="16" />创建班级考试</el-button
    ><el-button v-else @click="router.push('/mock')"
      ><Icon name="plus" :size="16" />创建个人模拟</el-button
    >
  </PageHeading>
  <div class="tab-row exam-tabs">
    <button
      v-for="t in tabs"
      :key="t"
      :class="{ active: filter === t }"
      :aria-pressed="filter === t"
      @click="filter = t"
    >
      {{ t }}
    </button>
  </div>
  <div class="exam-schedule">
    <section v-for="exam in exams" :key="exam.id" class="exam-entry">
      <div class="exam-day" :class="{ live: exam.status === '进行中' && !exam.receipt }" aria-hidden="true">
        <Icon v-if="exam.status === '草稿' && exam.durationMinutes" name="edit" :size="23" />
        <template v-else>
          <span>{{ month.format(new Date(exam.start)) }}</span>
          <b>{{ day.format(new Date(exam.start)).replace("日", "") }}</b>
        </template>
      </div>
      <div class="exam-copy">
        <div class="exam-name">
          <h2><RouterLink :to="detail(exam.id)">{{ exam.title }}</RouterLink></h2>
          <span class="tag" :class="exam.receipt ? 'gray' : exam.status === '进行中' ? 'green' : 'blue'">
            {{ exam.receipt ? "已交卷" : exam.status }}
          </span>
        </div>
        <div class="exam-facts">
          <span><Icon name="clock" :size="15" />
            <template v-if="exam.status === '草稿' && exam.durationMinutes">发布后立即开始 · {{ exam.durationMinutes }} 分钟</template>
            <template v-else>{{ formatTime(exam.start) }} — {{ formatTime(exam.end) }} · 北京时间</template>
          </span>
          <span><Icon :name="exam.personal ? 'lock' : 'users'" :size="15" />{{ exam.className }} · {{ exam.personal ? "仅自己可见" : "班级考试" }}</span>
          <span><Icon name="file" :size="15" />{{ exam.problemCount ?? exam.problemIds.length }} 道题目</span>
          <span v-if="exam.canManage && !exam.personal && exam.participantIds?.length">已交卷 {{ exam.submittedCount }} / {{ exam.participantIds.length }}</span>
          <span class="exam-quota"><Icon name="sparkles" :size="15" />{{ exam.model === "course-coder-v1" ? "AI 助手" : exam.model }} · {{ formatAIQuota(exam.requests, exam.tokens) }}</span>
        </div>
      </div>
      <el-button
        :type="exam.status === '进行中' && !exam.receipt ? 'primary' : 'default'"
        @click="router.push(exam.receipt && (!exam.canManage || exam.personal)
          ? examOverviewPath(exam.id) : detail(exam.id))"
      >{{ action(exam) }} <Icon name="arrow" :size="15" /></el-button>
    </section>
  </div>
  <el-empty v-if="!exams.length" description="暂无考试安排">
    <el-button v-if="!staff && !state.exams.length" @click="router.push('/classes?new=1')">加入班级</el-button>
  </el-empty>
</template>

<style scoped>
.exam-tabs { margin: 0; }
.exam-entry {
  display: grid;
  grid-template-columns: 65px minmax(0, 1fr) auto;
  align-items: center;
  gap: 24px;
  padding: 21px 0;
  border-bottom: 1px solid var(--line);
}
.exam-day {
  display: grid;
  justify-items: center;
  align-content: center;
  gap: 2px;
  min-height: 70px;
  border-radius: 16px;
  background: #eef3ff;
  color: #395ecf;
  font-size: 13px;
}
.exam-day.live { background: #dff8f1; color: #167a67; }
.exam-day b { font-size: 25px; line-height: 1.1; }
.exam-name, .exam-facts, .exam-facts > span { display: flex; align-items: center; gap: 8px; }
.exam-name, .exam-facts { flex-wrap: wrap; gap: 10px 18px; }
.exam-copy { min-width: 0; overflow-wrap: anywhere; }
.exam-copy h2 { font-size: 18px; color: var(--ink); margin: 0; }
.exam-copy h2 a { color: inherit; text-decoration: none; }
.exam-copy h2 a:hover { color: var(--blue); }
.exam-facts { margin-top: 10px; color: var(--secondary); font-size: 13px; }
.exam-facts svg { flex: none; color: #7086aa; }
.exam-quota { flex-basis: 100%; }
.exam-entry .el-button svg { transition: transform .18s; }
.exam-entry .el-button:hover svg { transform: translateX(3px); }
@media (max-width: 900px) {
  .exam-entry { grid-template-columns: 55px 1fr; gap: 15px; align-items: start; }
  .exam-entry .el-button { grid-column: 2; justify-self: start; }
  .exam-day { min-height: 60px; }
  .exam-name { gap: 7px 12px; }
  .exam-copy h2 { font-size: 16px; }
}
@media (max-width: 560px) {
  .exam-entry { grid-template-columns: 1fr; padding: 20px 0; }
  .exam-entry .el-button { grid-column: 1; }
  .exam-day { display: none; }
  .exam-facts { gap: 9px 14px; }
  .exam-facts span:first-child { width: 100%; }
}
</style>

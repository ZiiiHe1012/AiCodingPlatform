<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { state } from "../store";
import { formatTime } from "../domain";
import Icon from "./Icon.vue";
import LineField from "./LineField.vue";

const router = useRouter();
const rooms = computed(() => state.classes.filter(room => room.code && !room.archived));
const students = computed(() => new Set(rooms.value.flatMap(room => room.members.map(m => m.id))).size);
const exams = computed(() => state.exams.filter(e => !e.personal && e.canManage && e.status !== "已归档"));
const active = computed(() => exams.value.filter(e => e.status === "进行中"));
const pending = computed(() => exams.value.filter(e => e.status === "已结束" && !e.published));
const scheduled = computed(() => exams.value.filter(e => e.status === "已发布").sort((a, b) => Date.parse(a.start) - Date.parse(b.start)));
const schedule = computed(() => [
  ...active.value,
  ...scheduled.value,
  ...pending.value,
  ...exams.value.filter(e => e.status === "草稿"),
  ...exams.value.filter(e => e.published),
].slice(0, 6));
</script>

<template>
  <div class="page-heading">
    <h1>教学工作台</h1>
    <el-button v-if="rooms.length" type="primary" @click="router.push('/exams/new')">
      <Icon name="plus" :size="16" />创建班级考试
    </el-button>
    <el-button v-else type="primary" @click="router.push('/classes?new=1')">
      <Icon name="plus" :size="16" />创建班级
    </el-button>
  </div>
  <section class="overview" aria-label="教学概览">
    <RouterLink to="/classes"><span>教学班级</span><strong>{{ rooms.length }}</strong></RouterLink>
    <RouterLink to="/classes"><span>学生人数</span><strong>{{ students }}</strong></RouterLink>
    <RouterLink to="/exams"><span>进行中</span><strong>{{ active.length }}</strong></RouterLink>
    <RouterLink :to="pending.length ? '/grades?exam=' + pending[0].id : '/grades'">
      <span>待发布成绩</span><strong>{{ pending.length }}</strong>
    </RouterLink>
    <LineField />
  </section>
  <div class="teaching-columns">
    <section class="panel">
      <div class="panel-heading">
        <h2>近期考试</h2>
        <RouterLink to="/exams" class="text-link">全部考试<Icon name="arrow" :size="15" /></RouterLink>
      </div>
      <div v-if="!schedule.length" class="no-exams">
        <Icon name="calendar" :size="32" />
        <h3>还没有考试安排</h3>
        <RouterLink :to="rooms.length ? '/exams/new' : '/classes?new=1'" class="text-link">
          {{ rooms.length ? "创建第一场考试" : "创建班级并邀请学生" }}<Icon name="arrow" :size="15" />
        </RouterLink>
      </div>
      <RouterLink v-for="e in schedule" :key="e.id" class="event"
        :to="e.status === '已结束' || e.published ? '/grades?exam=' + e.id : '/exams/' + e.id">
        <span class="date">{{ e.status === "草稿" && e.durationMinutes ? "待定" : formatTime(e.start).split(' ')[0] }}</span>
        <div>
          <b>{{ e.title }}</b>
          <p>{{ e.className }} · {{ e.status === "草稿" && e.durationMinutes ? "发布后立即开始 · " + e.durationMinutes + " 分钟" : formatTime(e.start).split(' ')[1] }}
            <template v-if="e.status === '进行中'"> · <span class="submission-count">已交卷 {{ e.submittedCount }} / {{ e.participantIds?.length }}</span></template>
          </p>
        </div>
        <span class="tag" :class="e.status === '进行中' ? 'green' : 'blue'">{{ e.status === '已结束' ? '待发布成绩' : e.status }}</span>
        <Icon name="right" :size="16" />
      </RouterLink>
    </section>
    <section class="panel">
      <div class="panel-heading">
        <h2>我的班级</h2>
        <RouterLink to="/classes?new=1" class="text-link"><Icon name="plus" :size="15" />新建</RouterLink>
      </div>
      <RouterLink v-for="room in rooms.slice(0,5)" :key="room.id" :to="'/classes?room=' + room.id" class="event">
        <Icon name="users" :size="19" /><div><b>{{ room.name }}</b><p>{{ room.members.length }} 名学生</p></div>
        <Icon name="right" :size="16" />
      </RouterLink>
      <p v-if="!rooms.length" class="empty">暂无班级</p>
      <RouterLink v-if="rooms.length > 5" to="/classes" class="event text-link">查看全部班级</RouterLink>
      <div class="shortcuts">
        <RouterLink to="/banks"><Icon name="folder" />题库管理</RouterLink>
        <RouterLink to="/grades"><Icon name="graduation" />成绩复核</RouterLink>
        <a href="/settings/ai"><Icon name="sparkles" />AI 设置</a>
      </div>
    </section>
  </div>
</template>

<style scoped>
.overview {
  display: grid;
  grid-template-columns: repeat(4, 1fr) 24%;
  align-items: center;
  margin-bottom: 24px;
  padding: 8px 2%;
  border-radius: 18px;
  background: linear-gradient(110deg, #173b34, #1b5d51 72%, #247b6c);
  color: white;
  overflow: hidden;
}
.overview a { display: grid; gap: 10px; color: inherit; padding: 23px 12%; border-radius: 10px; }
.overview a + a { border-left: 1px solid #ffffff24; border-radius: 0; }
.submission-count { white-space: nowrap; }
.overview span { color: #d5e9e1; font-size: 13px; }
.overview strong { font-size: 34px; line-height: 1.12; font-variant-numeric: tabular-nums; }
.overview a:hover { background: #ffffff12; }
.overview :deep(.line-field) { margin: 0; width: 100%; min-width:0; height:120px; }
.overview :deep(canvas) { width:100%; height:100%; min-height:0; }
.overview :deep(.line-field::before), .overview :deep(.line-field::after) { color:#8bc7b4; }
.overview :deep(.field-caption button) { border-color:#80b8a6; color:#d0eee1; }
.teaching-columns { display:grid; grid-template-columns:minmax(0,1.85fr) minmax(286px,1fr); gap:22px; align-items:start; }
.teaching-columns .panel { padding: 0 22px; overflow:hidden; }
.teaching-columns .panel-heading { margin:0; min-height:66px; padding:0; }
.event { display:flex; align-items:center; gap:14px; border-top:1px solid var(--line); padding:19px 0; color:inherit; }
.event div { flex:1; min-width:0; }
.event b { display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-size:15px; }
.event:hover b, .shortcuts a:hover { color:var(--blue); }
.event p, .empty { margin:6px 0 0; color:var(--muted); font-size:13px; }
.date { color:var(--accent); background:var(--tint); padding:11px 10px; border-radius:10px; font-weight:600; font-variant-numeric:tabular-nums; }
.no-exams, .empty { display:grid; justify-items:center; align-content:center; gap:12px; padding:36px 8px; border-top:1px solid var(--line); }
.no-exams { min-height:239px; color:#78978a; }
.no-exams h3 { color:var(--ink); font-size:16px; }
.shortcuts { border-top:1px solid var(--line); padding:18px 0; display:flex; justify-content:space-around; }
.shortcuts a { display:grid; gap:7px; justify-items:center; font-size:13px; color:var(--muted); }
@media (max-width:1050px) {
  .teaching-columns { grid-template-columns:1fr; }
  .overview { grid-template-columns:repeat(4, 1fr); }
  .overview > :last-child { display:none; }
}
@media (max-width:550px) {
  .overview { grid-template-columns:repeat(2, minmax(0, 1fr)); padding:8px; }
  .overview a { padding:16px 18px; text-align:left; }
  .overview a + a { border-left:0; }
  .overview a:nth-child(even) { border-left:1px solid #ffffff24; }
  .overview a:nth-child(n+3) { border-top:1px solid #ffffff24; }
  .submission-count { white-space: nowrap; }
  .overview span { font-size:12px; }
  .overview strong { font-size:25px; }
  .date { display:none; }
  .event { gap:8px; }
  .teaching-columns .panel { padding:0 15px; }
}
</style>

<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { state } from "../store";
import { formatTime } from "../domain";
import Icon from "./Icon.vue";
import CodeScene from "./CodeScene.vue";

const router = useRouter();
const rooms = computed(() => state.classes.filter(room => room.code && !room.archived));
const students = computed(() => new Set(rooms.value.flatMap(room => room.members.map(m => m.id))).size);
const exams = computed(() => state.exams.filter(e => !e.personal && e.canManage && e.status !== "已归档"));
const active = computed(() => exams.value.filter(e => e.status === "进行中"));
const pending = computed(() => exams.value.filter(e => e.status === "已结束" && !e.published));
const schedule = computed(() => [
  ...active.value,
  ...exams.value.filter(e => e.status === "已发布").reverse(),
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
    <CodeScene studio />
  </section>
  <div class="teaching-columns">
    <section class="panel">
      <div class="panel-heading">
        <h2>近期考试</h2>
        <RouterLink to="/exams" class="text-link">全部考试<Icon name="arrow" :size="15" /></RouterLink>
      </div>
      <div v-if="!schedule.length" class="no-exams">
        <img src="/empty-calendar.svg" width="144" height="96" alt="" />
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
            <template v-if="e.status === '进行中'"> · 已交卷 {{ e.submittedCount }} / {{ e.participantIds?.length }}</template>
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
  margin-bottom: 22px;
  padding: 0 2%;
  border-radius: 14px;
  color: white;
  overflow: hidden;
}
.overview a { display: grid; gap: 9px; color: inherit; padding: 25px 0 25px 12%; border-radius:10px; transition:background-color .16s; }
.overview a:hover, .overview a:focus-visible { background:#ffffff18; outline-color:white; }
.overview span { color: #dae6ff; font-size: 14px; }
.overview strong { font-size: 32px; line-height: 1.12; font-variant-numeric: tabular-nums; }
.overview .code-scene { height:124px; margin:8px 0; }
.teaching-columns { display:grid; grid-template-columns:minmax(0,1.85fr) minmax(286px,1fr); gap:clamp(28px,4vw,60px); align-items:start; }
.teaching-columns .panel { min-width: 0; }
.teaching-columns .panel-heading { margin:0; min-height:66px; padding:0; }
.event { display:flex; align-items:center; gap:14px; border-top:1px solid var(--line); padding:18px 0; color:inherit; }
.event div { flex:1; min-width:0; }
.event b { display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-size:15px; }
.event:hover b, .shortcuts a:hover { color:var(--blue); }
.event > svg:first-child { box-sizing: content-box; padding: 10px; background:#ebf1ff; color:var(--blue); border-radius:12px; }
.event > svg:last-child { color:#8ba0bd; transition:transform .16s; }
.event:hover > svg:last-child { color:var(--blue); transform:translateX(3px); }
.shortcuts a svg { color:var(--blue); transition:transform .18s; }
.shortcuts a:nth-child(2) svg { color:#178f84; }
.shortcuts a:last-child svg { color:var(--blue); }
.shortcuts a:hover svg { transform:translateY(-3px); }
.event p, .empty { margin:6px 0 0; color:var(--muted); font-size:13px; }
.date { font-variant-numeric:tabular-nums; color:var(--blue); background:#f1f6ff; padding:10px; border-radius:8px; font-weight:600; }
.no-exams, .empty { display:grid; justify-items:center; align-content:center; gap:12px; padding:36px 8px; border-top:1px solid var(--line); }
.no-exams { min-height:239px; color:#7891ba; }
.no-exams h3 { color:#41526b; font-size:16px; }
.shortcuts { border-top:1px solid var(--line); padding:18px 0; display:flex; justify-content:space-around; }
.shortcuts a { display:grid; gap:7px; justify-items:center; font-size:13px; color:#4b5e79; }
@media (max-width:1050px) {
  .teaching-columns { grid-template-columns:1fr; }
  .overview { grid-template-columns:repeat(4, 1fr); }
  .overview > :last-child { display:none; }
}
@media (max-width:550px) {
  .overview a { padding:20px 0; text-align:center; }
  .overview span { font-size:12px; }
  .overview strong { font-size:25px; }
  .date { display:none; }
  .event { gap:8px; }
  .event b { white-space: normal; overflow-wrap: anywhere; }
}
</style>

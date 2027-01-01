<script setup lang="ts">
import { openWorkspaceWindow, workspacePath } from "../workspaceWindow";
import { computed, ref } from "vue";
import { state, userId } from "../store";
import {
  dailyActivity,
  currentStreak,
  dayKey,
} from "../activity";
import { weightedScore, formatTime } from "../domain";
import Icon from "../components/Icon.vue";
import CodeScene from "../components/CodeScene.vue";
import ProfileAvatar from "../components/ProfileAvatar.vue";
import TeachingHome from "../components/TeachingHome.vue";
import ContributionGrid from "../components/ContributionGrid.vue";
const now = new Date(),
  year = ref(now.getFullYear()),
  selectedDay = ref(dayKey(now));
const profile = computed(() => state.profile!);
const nextExam = computed(() => state.exams.filter(e => !e.receipt && ["进行中","已发布"].includes(e.status))
  .sort((a,b) => a.status === b.status ? a.start.localeCompare(b.start) : a.status === "进行中" ? -1 : 1)[0]);
const latestDraft = computed(() => state.problems.filter(p => p.draftAt && !p.solved)
  .sort((a,b) => b.draftAt!.localeCompare(a.draftAt!))[0]);
const submissions = computed(() =>
  state.submissions.filter((s) => s.userId === userId()),
);
const practice = computed(() => submissions.value.filter(s => !s.examId));
const activity = computed(() => dailyActivity(state.learning?.practice ?? practice.value.map(s => [s.createdAt, s.problemId])));
const counts = computed(() =>
  Object.fromEntries(
    Object.entries(activity.value).map(([date, entries]) => [
      date,
      entries.length,
    ]),
  ),
);
const completed = computed(
  () => state.learning?.completed ??
    new Set(
      submissions.value
        .filter((s) => s.status === "COMPLETED")
        .map((s) => s.problemId),
    ).size,
);
const days = computed(
  () =>
    Object.keys(activity.value).filter((d) => d.startsWith(String(year.value)))
      .length,
);
const streak = computed(() => currentStreak(Object.keys(activity.value), now));
const years = computed(() =>
  Array.from(
    {
      length:
        now.getFullYear() -
        Math.min(
          now.getFullYear(),
          new Date(profile.value.joinedAt).getFullYear(),
        ) +
        1,
    },
    (_, i) => now.getFullYear() - i,
  ),
);
const selectedEntries = computed(() =>
  [
    ...new Set(
      activity.value[selectedDay.value] || [],
    ),
  ]
    .map((id) => state.problems.find((p) => p.id === id))
    .filter(Boolean),
);
const recent = computed(() => {
  const entries = [...practice.value].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  const used = new Set<string>();
  return entries
    .filter((e) => {
      if (used.has(e.problemId)) return false;
      used.add(e.problemId);
      return true;
    })
    .slice(0, 4)
    .map((e) => ({
      ...e,
      problem: state.problems.find((p) => p.id === e.problemId),
    }));
});
const bestScore = computed(() => {
  if (state.learning) return state.learning.best?.toFixed(0) ?? "—";
  const scores = submissions.value.flatMap(s => s.scores ? [weightedScore(s.scores, s.problemSnapshot?.weights)] : []);
  return scores.length ? Math.max(...scores).toFixed(0) : "—";
});
function selectYear(value: number) {
  year.value = value;
  selectedDay.value =
    value === now.getFullYear() ? dayKey(now) : value + "-12-31";
}
</script>
<template>
  <TeachingHome v-if="profile && profile.role !== 'student'" />
  <div v-else-if="profile" class="personal-home">
    <section class="panel personal-header">
      <CodeScene studio />
      <div class="personal-identity">
        <RouterLink to="/settings/edit" class="personal-edit" aria-label="编辑资料" title="编辑资料">
          <ProfileAvatar :name="profile.nickname" :avatar="profile.avatar" :size="92" />
          <span><Icon name="edit" :size="16" /></span>
        </RouterLink>
        <div class="personal-name">
          <div>
            <h1>{{ profile.nickname }}</h1>
            <span class="tag blue">{{
              { student: "学生", teacher: "教师", admin: "管理员" }[
                profile.role
              ]
            }}</span>
          </div>
          <span>@{{ profile.username }}</span>
        </div>
      </div>
      <div class="personal-details">
        <p v-if="profile.bio">{{ profile.bio }}</p>
        <div class="personal-meta">
          <span v-if="profile.className"
            ><Icon name="graduation" :size="16" />{{ profile.className }}</span
          ><span
            ><Icon name="calendar" :size="15" />{{
              new Date(profile.joinedAt).toLocaleDateString("zh-CN", {
                year: "numeric",
                month: "long",
              })
            }}加入</span
          >
        </div>
        <div v-if="profile.skills.length" class="personal-skills">
          <span v-for="skill in profile.skills" :key="skill">{{ skill }}</span>
        </div>
      </div>
    </section>
    <section v-if="nextExam || latestDraft" class="panel resume-panel">
      <RouterLink v-if="nextExam" :to="'/exams/' + nextExam.id">
        <Icon name="calendar" />
        <span><b>{{ nextExam.title }}</b>
          <small>{{ nextExam.status === "进行中" ? formatTime(nextExam.end) + " 截止" : formatTime(nextExam.start) + " 开考" }}</small>
        </span>
        {{ nextExam.status === "进行中" ? "参加考试" : "查看安排" }}<Icon name="arrow" :size="16" />
      </RouterLink>
      <a v-if="latestDraft" :href="workspacePath(latestDraft.id)" target="_blank" rel="noopener"
        @click="openWorkspaceWindow(latestDraft.id, $event)">
        <Icon name="code" /><span><b>{{ latestDraft.title }}</b><small>最近保存于 {{ formatTime(latestDraft.draftAt!) }}</small></span>
        继续练习<Icon name="diagonal" :size="16" />
      </a>
    </section>
    <div class="personal-bottom-grid">
      <section class="panel personal-recent">
        <div class="panel-heading">
          <h2>最近练习</h2>
          <RouterLink to="/problems" class="text-link"
            >探索题库<Icon name="arrow" :size="15"
          /></RouterLink>
        </div>
        <div v-if="recent.length" class="personal-project-list">
          <a
            v-for="entry in recent"
            :key="entry.id"
            :href="workspacePath(entry.problemId)" target="_blank" rel="noopener"
            @click="openWorkspaceWindow(entry.problemId, $event)"
            ><span class="personal-project-icon"
              ><Icon name="code" :size="19"
            /></span>
            <div>
              <b>{{ entry.problem?.title || entry.problemId }}</b
              ><span
                >{{ entry.problem?.type }} ·
                {{ formatTime(entry.createdAt) }}</span
              >
            </div>
            <span v-if="entry.scores" class="personal-project-score"
              >{{
                weightedScore(
                  entry.scores,
                  entry.problemSnapshot?.weights,
                ).toFixed(0)
              }}<small>分</small></span
            ><Icon name="right" :size="17"
          /></a>
        </div>
        <div v-else class="personal-empty">
          <img src="/quiet-desk.svg" alt="" />
          <p>还没有练习记录</p>
          <RouterLink to="/problems" class="text-link"
            >选择第一个项目<Icon name="arrow" :size="15"
          /></RouterLink>
        </div>
      </section>
      <section class="panel personal-overview">
        <div class="panel-heading"><h2>学习概览</h2></div>
        <dl>
          <div>
            <dt><Icon name="success" :size="17" />完成项目</dt>
            <dd>{{ completed }}<span>个</span></dd>
          </div>
          <div>
            <dt><Icon name="calendar" :size="17" />{{ year }} 年活跃</dt>
            <dd>{{ days }}<span>天</span></dd>
          </div>
          <div>
            <dt><Icon name="zap" :size="17" />连续练习</dt>
            <dd>{{ streak }}<span>天</span></dd>
          </div>
          <div>
            <dt><Icon name="trophy" :size="17" />最高成绩</dt>
            <dd>{{ bestScore }}<span>分</span></dd>
          </div>
        </dl>
        <RouterLink to="/reports" class="text-link"
          >查看学习记录<Icon name="arrow" :size="15"
        /></RouterLink>
      </section>
    </div>
    <section v-if="practice.length" class="panel contribution-panel">
      <div class="panel-heading">
        <h2><Icon name="activity" :size="19" />练习日历</h2>
        <el-select
          :model-value="year"
          @change="selectYear"
          aria-label="练习年份"
          style="width: 108px"
          ><el-option v-for="y in years" :key="y" :label="y + ' 年'" :value="y"
        /></el-select>
      </div>
      <ContributionGrid
        :year="year"
        :counts="counts"
        :selected="selectedDay"
        @select="selectedDay = $event"
      />
      <div class="contribution-detail">
        <b>{{ selectedDay.slice(5).replace("-", " 月 ") }} 日</b>
        <div v-if="selectedEntries.length" class="contribution-projects">
          <a
            v-for="p in selectedEntries"
            :key="p!.id"
            :href="workspacePath(p!.id)" target="_blank" rel="noopener"
            @click="openWorkspaceWindow(p!.id, $event)"
            >{{ p!.title }}<Icon name="diagonal" :size="13"
          /></a>
        </div>
        <span v-else>暂无练习记录</span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.resume-panel { border-bottom:1px solid var(--line); }
.resume-panel a > svg:first-child {
  width: 38px;
  height: 38px;
  padding: 9px;
  color: var(--blue);
  background: #edf3ff;
  border-radius: 11px;
}
.resume-panel a:first-child:not([target]) > svg:first-child { color: #d86449; background: #ffede5; }
.resume-panel a > svg:last-child { transition: transform .18s; }
.resume-panel a:hover > svg:last-child { transform: translateX(3px); }
.resume-panel a { display:flex; gap:12px; align-items:center; color:var(--blue); padding:17px 0; font-size:14px; }
.resume-panel a + a { border-top:1px solid var(--line); }
.resume-panel span { flex:1; display:grid; gap:4px; min-width:0; }
.resume-panel b { color:#1e2f49; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:15px; }
.resume-panel a:hover b { color:var(--blue); }
.resume-panel small { font-size:13px; color:#61748e; }
</style>

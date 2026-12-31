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
const activity = computed(() => dailyActivity(practice.value));
const counts = computed(() =>
  Object.fromEntries(
    Object.entries(activity.value).map(([date, entries]) => [
      date,
      entries.length,
    ]),
  ),
);
const completed = computed(
  () =>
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
      (activity.value[selectedDay.value] || []).map((e) => e.problemId),
    ),
  ]
    .map((id) => state.problems.find((p) => p.id === id))
    .filter(Boolean),
);
const starters = computed(() => {
  const byType = new Map<string, (typeof state.problems)[number]>();
  for (const item of state.problems) {
    if (!byType.has(item.type)) byType.set(item.type, item);
  }
  return [...byType.values()].slice(0, 4);
});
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
    <section class="personal-header">
      <svg class="practice-art" viewBox="0 0 550 240" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">
        <defs>
          <linearGradient id="contours" x1="0" y1="0" x2="1" y2="0">
            <stop stop-color="#338c76" stop-opacity="0" />
            <stop offset=".45" stop-color="#338c76" stop-opacity=".66" />
            <stop offset="1" stop-color="#16483f" />
          </linearGradient>
        </defs>
        <path v-for="i in 44" :key="i" fill="none" stroke="url(#contours)" stroke-width="1.25"
          :d="`M0 ${120+i*3} C130 ${-85+i*7} 205 ${362-i*6} 335 ${115+i*2} S480 ${22+i*6} 580 ${-40+i*4}`" />
      </svg>
      <span class="personal-eyebrow">个人学习空间</span>
      <div class="personal-identity">
        <ProfileAvatar :name="profile.nickname" :color="profile.avatar" :size="58" />
        <div class="personal-name">
          <h1>{{ profile.nickname }}</h1>
          <span>@{{ profile.username }}<template v-if="profile.className"> · {{ profile.className }}</template></span>
        </div>
        <RouterLink to="/settings" class="personal-edit" aria-label="编辑资料" title="编辑资料">
          <Icon name="edit" :size="16" />
        </RouterLink>
      </div>
      <p v-if="profile.bio">{{ profile.bio }}</p>
      <div v-if="profile.skills.length" class="personal-skills">
        <span v-for="skill in profile.skills" :key="skill">{{ skill }}</span>
      </div>
      <div class="practice-actions">
        <a v-if="latestDraft" class="practice-start" :href="workspacePath(latestDraft.id)" target="_blank" rel="noopener"
          @click="openWorkspaceWindow(latestDraft.id, undefined, $event)">
          继续练习<Icon name="arrow" :size="16" />
        </a>
        <RouterLink v-else class="practice-start" to="/problems">开始练习<Icon name="arrow" :size="16" /></RouterLink>
        <span v-if="latestDraft" class="draft-name" :title="latestDraft.title">{{ latestDraft.title }}</span>
        <RouterLink v-else to="/classes"><Icon name="users" :size="16" />我的班级</RouterLink>
      </div>
    </section>
    <section v-if="nextExam" class="panel resume-panel">
      <RouterLink :to="'/exams/' + nextExam.id">
        <Icon name="calendar" />
        <span><b>{{ nextExam.title }}</b>
          <small>{{ nextExam.status === "进行中" ? formatTime(nextExam.end) + " 截止" : formatTime(nextExam.start) + " 开考" }}</small>
        </span>
        {{ nextExam.status === "进行中" ? "参加考试" : "查看安排" }}<Icon name="arrow" :size="16" />
      </RouterLink>
    </section>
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
            @click="openWorkspaceWindow(p!.id, undefined, $event)"
            >{{ p!.title }}<Icon name="diagonal" :size="13"
          /></a>
        </div>
        <span v-else>暂无练习记录</span>
      </div>
    </section>
    <div class="personal-bottom-grid">
      <section class="panel personal-recent">
        <div class="panel-heading">
          <h2>{{ recent.length ? "最近练习" : "从这里开始" }}</h2>
          <RouterLink to="/problems" class="text-link"
            >探索题库<Icon name="arrow" :size="15"
          /></RouterLink>
        </div>
        <div v-if="recent.length" class="personal-project-list">
          <a
            v-for="entry in recent"
            :key="entry.id"
            :href="workspacePath(entry.problemId)" target="_blank" rel="noopener"
            @click="openWorkspaceWindow(entry.problemId, undefined, $event)"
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
        <div v-else-if="starters.length" class="personal-project-list">
          <a v-for="item in starters" :key="item.id" :href="workspacePath(item.id)"
            target="_blank" rel="noopener" @click="openWorkspaceWindow(item.id, undefined, $event)">
            <span class="personal-project-icon"><Icon name="code" :size="19" /></span>
            <div><b>{{ item.title }}</b><span>{{ item.type }} · {{ item.stack }}</span></div>
            <Icon name="diagonal" :size="16" />
          </a>
        </div>
        <div v-else class="personal-empty">暂无可练习的题目</div>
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
  </div>
</template>

<style scoped>
.resume-panel { padding:0 24px; }
.resume-panel a { display:flex; gap:12px; align-items:center; color:var(--blue); padding:17px 0; font-size:14px; }
.resume-panel a + a { border-top:1px solid var(--line); }
.resume-panel span { flex:1; display:grid; gap:4px; min-width:0; }
.resume-panel b { color:#1e2f49; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:15px; }
.resume-panel a:hover b { color:var(--blue); }
.resume-panel small { font-size:13px; color:#61748e; }
</style>

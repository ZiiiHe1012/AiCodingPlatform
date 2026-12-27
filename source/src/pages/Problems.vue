<script setup lang="ts">
import PageHeading from "../components/PageHeading.vue";
import { openWorkspaceWindow, workspacePath } from "../workspaceWindow";
import { ref, computed, watch } from "vue";
import { useRouter, useRoute } from "vue-router";
import { state } from "../store";
import type { Problem } from "../types";
import Icon from "../components/Icon.vue";
const route = useRoute(),
  router = useRouter();
const query = ref(String(route.query.q || "")),
  difficulty = ref(""),
  type = ref(""),
  stack = ref(""),
  status = ref(""),
  tag = ref(""),
  page = ref(1);
const published = computed(() => state.problems.filter(p => p.status === "已发布"));
const stacks = computed(() => [...new Set(published.value.map(p => p.stack))]);
const difficulties = computed(() => [...new Set(published.value.map(p => p.difficulty))]);
const types = computed(() => [...new Set(published.value.map(p => p.type))]);
const repositories = computed(() => [...new Set(published.value.filter(p => p.codeLines).map(p => p.stack))]);
function completion(p: Problem) {
  if (p.solved) return "已完成";
  if (p.draftAt || p.attempts) return "进行中";
  return "未开始";
}
const keyword = computed(() => query.value.trim().toLowerCase());
const filtered = computed(() =>
  published.value.filter(
    (p) =>
      (!keyword.value ||
        `${p.title}${p.id}${p.tags.join("")}`
          .toLowerCase()
          .includes(keyword.value)) &&
      (!difficulty.value || p.difficulty === difficulty.value) &&
      (!type.value || p.type === type.value) &&
      (!stack.value || p.stack === stack.value) &&
      (!tag.value || p.tags.includes(tag.value)) &&
      (!status.value || status.value === completion(p)),
  ),
);
const tags = computed(() => [
  ...new Set(published.value.flatMap((p) => p.tags)),
]);
watch([query, difficulty, type, stack, status, tag], () => { page.value = 1; });
function clear() {
  query.value =
    difficulty.value =
    type.value =
    stack.value =
    status.value =
    tag.value =
      "";
  page.value = 1;
}
</script>
<template>
  <PageHeading scene="book">
    <div>
      <h1>探索题库</h1>
    </div>
    <el-button @click="router.push('/banks')"
      ><Icon name="folder" :size="16" />管理我的题库</el-button
    >
  </PageHeading>
  <div v-if="repositories.length" class="repo-shortcuts">
    <button
      v-for="(t, i) in repositories"
      :key="t"
      :class="{ active: stack === t }"
      :aria-pressed="stack === t"
      @click="stack = stack === t ? '' : t"
    >
      <span class="repo-symbol"
        ><Icon :name="['list', 'code', 'settings', 'book', 'chart'][i] || 'code'" :size="21"
      /></span>
      <div>
        <b>{{ t.split(' / ').at(-1) }}</b
        ><small
          >{{ published.filter(p => p.stack === t).length }}道题目</small
        >
      </div>
    </button>
  </div>
  <section class="panel filter-panel catalog-filters">
    <div class="filter-row">
      <el-input
        v-model="query"
        placeholder="搜索题号、题目或关键词"
        clearable
        class="search-input"
        ><template #prefix
          ><Icon name="search" :size="16" /></template></el-input
      ><el-select
        v-if="difficulties.length > 1"
        v-model="difficulty"
        placeholder="全部难度"
        clearable
        aria-label="题目难度"
        ><el-option
          v-for="d in difficulties"
          :key="d"
          :value="d" /></el-select
      ><el-select
        v-model="status"
        placeholder="完成状态"
        clearable
        aria-label="完成状态"
        ><el-option label="已完成" value="已完成" /><el-option label="进行中" value="进行中" /><el-option
          label="未开始"
          value="未开始" /></el-select
      ><el-select
        v-model="tag"
        placeholder="能力标签"
        clearable
        aria-label="能力标签"
        ><el-option v-for="t in tags" :key="t" :value="t" /></el-select
      ><el-select
        v-if="types.length > 1" v-model="type" placeholder="任务类型" clearable aria-label="任务类型"
        ><el-option v-for="t in types" :key="t" :value="t" /></el-select
      ><el-select
        v-if="stacks.length !== repositories.length" v-model="stack"
        placeholder="技术栈"
        clearable
        aria-label="技术栈"
        ><el-option v-for="s in stacks" :key="s" :value="s" /></el-select
      ><button class="text-link" @click="clear">重置筛选</button>
    </div>
  </section>
  <div class="all-problems">
    <section class="panel problem-list">
      <div class="panel-heading">
        <h2>
          {{ filtered.length < published.length ? "筛选结果" : "全部题目" }} <span class="count-badge">{{ filtered.length }}</span>
        </h2>
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th>题目名称</th>
              <th>难度</th>
              <th>题型</th>
              <th>完成状态</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="p in filtered.slice((page - 1) * 20, page * 20)"
              :key="p.id"
              class="clickable-row"
              @click="openWorkspaceWindow(p.id)"
            >
              <td>
                <a
                  class="table-title"
                  :href="workspacePath(p.id)" target="_blank" rel="noopener"
                  @click.stop="openWorkspaceWindow(p.id, undefined, $event)"
                  >{{ p.title }}</a
                >
                <div class="table-sub">
                  {{ p.id }}<template v-if="p.codeLines"> · {{ p.codeLines.toLocaleString() }}行源码</template>
                  <button v-for="label in p.codeLines ? p.tags.slice(-2) : p.tags" :key="label" class="catalog-tag"
                    :aria-label="'筛选标签 ' + label" :class="{ active: tag === label }" @click.stop="tag = label">{{ label }}</button>
                </div>
              </td>
              <td>
                <span
                  class="tag"
                  :class="
                    p.difficulty === '简单'
                      ? 'green'
                      : p.difficulty === '困难'
                        ? 'orange'
                        : 'blue'
                  "
                  >{{ p.difficulty }}</span
                >
              </td>
              <td>{{ p.type }}</td>
              <td>
                <span
                  class="status-label"
                  :class="p.solved ? 'positive' : completion(p) === '进行中' ? 'in-progress' : 'muted'"
                  ><Icon
                    :name="p.solved ? 'success' : completion(p) === '进行中' ? 'clock' : 'circle'"
                    :size="14"
                  />{{ completion(p) }}</span
                >
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <el-empty
        v-if="!filtered.length"
        description="没有匹配的题目，试试调整筛选条件"
        ><el-button @click="clear">清除筛选</el-button></el-empty
      >
      <div class="table-footer">
        <span>共 {{ filtered.length }} 道题目 · 每页 20 条</span
        ><el-pagination
          v-model:current-page="page"
          :total="filtered.length"
          :page-size="20"
          layout="prev,pager,next"
        />
      </div>
    </section>
  </div>
</template>

<style scoped>
.repo-shortcuts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(122px, 1fr));
  gap: 10px;
  margin-bottom: 23px;
}
.repo-shortcuts button {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--ink);
  padding: 6px 4px 12px;
  text-align: left;
  font-size: 15px;
  border: 0;
  background: transparent;
  position: relative;
}
.repo-shortcuts button::after {
  position: absolute;
  content: "";
  inset: auto 12% 0 0;
  height: 3px;
  border-radius: 3px;
  background: var(--blue);
  transform: scaleX(0);
  transition: transform .2s;
}
.repo-shortcuts button.active::after { transform: scaleX(1); }
.repo-shortcuts button:is(:hover, .active) { color: var(--blue); }
.repo-shortcuts small { display: block; margin-top: 4px; font-size: 12px; color: var(--secondary); }
.repo-symbol {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 13px;
  color: var(--blue);
  background: #e7f0ff;
  transition: transform .2s;
}
.repo-shortcuts button:hover .repo-symbol { transform: translateY(-3px); }
.repo-shortcuts button:nth-child(2) .repo-symbol { background: #f1edff; color: #7751ce; }
.repo-shortcuts button:nth-child(3) .repo-symbol { background: #def8ef; color: #147960; }
.repo-shortcuts button:nth-child(4) .repo-symbol { background: #fff1e1; color: #b25c10; }
.repo-shortcuts button:nth-child(5) .repo-symbol { background: #e4f5ff; color: #1770a2; }
@media (max-width: 980px) {
  .repo-shortcuts { grid-template-columns: repeat(5, minmax(0,1fr)); gap: 4px; margin-bottom: 16px; }
  .repo-shortcuts button { flex-direction: column; text-align: center; font-size: clamp(11px, 3.3vw, 14px); padding: 0 0 8px; gap: 6px; }
  .repo-shortcuts button::after { right: 0; }
  .repo-shortcuts small { font-size: 11px; margin-top: 2px; }
  .repo-symbol { width: 35px; height: 35px; border-radius: 11px; }
}
.catalog-filters { container-type: inline-size; }
.catalog-filters .el-select { width: clamp(106px, 12cqw, 152px); }
@container (max-width: 890px) {
  .catalog-filters .filter-row {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
  .catalog-filters .search-input { grid-column: span 2; max-width: none; }
  .catalog-filters .el-select { width: 100%; min-width: 0; }
}
@container (max-width: 485px) {
  .catalog-filters .filter-row { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
}
.problem-list .table-title { font-size: 14px; color: #243854; }
.problem-list .table-sub { font-size: 12px; color: var(--muted); }
.clickable-row { transition: background-color .15s; }
.clickable-row:hover, .clickable-row:focus-within { background: #f5f8ff; }
.clickable-row:hover .table-title, .in-progress { color: var(--blue); }
.catalog-tag {
  margin: 2px 0 2px 6px;
  padding: 2px 7px;
  border: none;
  border-radius: 5px;
  background: #f1f4fa;
  color: #536680;
  font-size: inherit;
}
.catalog-tag:hover, .catalog-tag:focus-visible, .catalog-tag.active {
  color: var(--blue);
  background: #e3ecff;
}
@media (max-width: 760px) {
  .catalog-filters { margin-bottom: 16px; }
  .problem-list table, .problem-list tbody { display: block; min-width: 0; }
  .problem-list thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .problem-list .clickable-row {
    display: grid;
    grid-template-columns: auto 1fr auto;
    align-items: center;
    gap: 8px 12px;
    padding: 14px 0;
    border-top: 1px solid var(--line);
  }
  .problem-list .clickable-row td { display: block; padding: 0; border: none; }
  .problem-list .clickable-row td:first-child { grid-column: 1 / -1; }
  .problem-list .clickable-row .table-title { font-size: 15px; }
  .problem-list .table-sub { line-height: 1.7; }
  .catalog-tag { padding: 3px 5px; }
  .table-footer { padding: 10px; flex-wrap: wrap; }
}
</style>

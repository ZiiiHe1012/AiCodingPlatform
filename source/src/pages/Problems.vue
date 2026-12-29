<script setup lang="ts">
import PageHeading from "../components/PageHeading.vue";
import { openWorkspaceWindow, workspacePath } from "../workspaceWindow";
import { ref, computed, watch, toRefs } from "vue";
import { useRouter, useRoute } from "vue-router";
import { state } from "../store";
import { useListView } from "../listView";
import type { Problem } from "../types";
import Icon from "../components/Icon.vue";
const route = useRoute(),
  router = useRouter();
const routeSearch = String(route.query.q || "");
const emptyFilters = { query: "", difficulty: "", type: "", stack: "", status: "", tag: "" };
const { view: filters } = useListView("catalog", { ...emptyFilters, query: routeSearch, page: 1 }, undefined, routeSearch);
const { query, difficulty, type, stack, status, tag, page } = toRefs(filters);
const expanded = ref(false);
const activeFilters = computed(() =>
  (["difficulty", "status", "tag", "type", "stack"] as const).filter(key => filters[key]),
);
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
page.value = Math.max(1, Math.min(Math.floor(page.value), Math.ceil(filtered.value.length / 20)));
watch([query, difficulty, type, stack, status, tag], () => { page.value = 1; });
const repoIcons: Record<string,string> = {
  django: "settings", sympy: "math", pytest: "list", sphinx: "book", xarray: "grid",
};
function clear() {
  Object.assign(filters, emptyFilters);
  page.value = 1;
}
</script>
<template>
  <PageHeading scene="book" compact>
    <div>
      <h1>探索题库</h1>
    </div>
    <el-button @click="router.push('/banks')"
      ><Icon name="folder" :size="16" />管理我的题库</el-button
    >
  </PageHeading>
  <div v-if="repositories.length" class="repo-shortcuts">
    <button
      v-for="t in repositories"
      :key="t"
      :class="{ active: stack === t }"
      :aria-pressed="stack === t"
      @click="stack = stack === t ? '' : t"
    >
      <span class="repo-symbol"
        ><Icon :name="repoIcons[t.split(' / ').at(-1)!.toLowerCase()] || 'code'" :size="25"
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
          ><Icon name="search" :size="16" /></template></el-input>
      <button class="text-link filter-toggle" aria-controls="catalog-options"
        :aria-expanded="expanded" @click="expanded = !expanded">
        <Icon name="filter" :size="16" />{{ expanded ? "收起" : "筛选" }}
      </button>
      <div id="catalog-options" :class="{ expanded }">
        <el-select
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
    </div>
    <div v-if="!expanded && activeFilters.length" class="active-filters">
      <button v-for="key in activeFilters" :key="key" class="text-link"
        :aria-label="'取消筛选 ' + filters[key]" @click="filters[key] = ''">
        {{ filters[key] }} <Icon name="close" :size="14" />
      </button>
    </div>
  </section>
  <div class="all-problems">
    <section class="panel problem-list">
      <div class="panel-heading">
        <h2>
          {{ filtered.length < published.length ? "筛选结果" : "全部题目" }} <span :key="filtered.length" class="count-badge" aria-live="polite">{{ filtered.length }}</span>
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
                  <button v-for="label in (p.codeLines ? p.tags.slice(-2) : p.tags).filter(t => t !== p.type)"
                    :key="label" class="catalog-tag" :aria-label="'筛选标签 ' + label"
                    :aria-pressed="tag === label" @click.stop="tag = tag === label ? '' : label">{{ label }}</button>
                </div>
              </td>
              <td>
                <span class="difficulty" :data-level="p.difficulty">{{ p.difficulty }}</span>
              </td>
              <td>
                <button v-if="p.tags.includes(p.type)" class="catalog-type" :aria-label="'筛选标签 ' + p.type"
                  :aria-pressed="tag === p.type" @click.stop="tag = tag === p.type ? '' : p.type">{{ p.type }}</button>
                <template v-else>{{ p.type }}</template>
              </td>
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
@media (min-width: 761px) {
  .problem-list .clickable-row td { padding-block: 9px; line-height: 1.45; }
  .problem-list .clickable-row td:first-child { width: 57%; }
  .problem-list th { height: 38px; padding-block: 7px; }
  .problem-list .panel-heading { padding-block: 9px 14px; }
  .catalog-filters { margin-bottom: 12px; }
}
.repo-shortcuts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(122px, 1fr));
  margin-bottom: 18px;
}
.repo-shortcuts button {
  display: flex;
  align-items: center;
  gap: 11px;
  justify-content: center;
  color: var(--ink);
  padding: 6px 4px 12px;
  text-align: left;
  font-size: 15px;
  border: 0;
  background: transparent;
  position: relative;
}
.repo-shortcuts button + button { border-left: 1px solid var(--line); }
.repo-shortcuts button::after {
  position: absolute;
  content: "";
  inset: auto 12% 0;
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
  width: 30px;
  height: 36px;
  color: var(--blue);
  transition: transform .18s var(--ease-out);
}
.repo-shortcuts button:is(:hover, :focus-visible) .repo-symbol { transform: translateY(-2px); }
@media (max-width: 980px) {
  .repo-shortcuts { grid-template-columns: repeat(5, minmax(0,1fr)); gap: 4px; margin-bottom: 16px; }
  .repo-shortcuts button { flex-direction: column; text-align: center; font-size: clamp(11px, 3.3vw, 14px); padding: 0 0 8px; gap: 6px; }
  .repo-shortcuts button + button { border-left: 1px solid var(--line); }
.repo-shortcuts button::after { right: 0; }
  .repo-shortcuts small { font-size: 11px; margin-top: 2px; }
  .repo-symbol { height: 32px; }
}
.catalog-filters { container-type: inline-size; }
.filter-toggle, .active-filters { display: none; }
#catalog-options { display: contents; }
.catalog-filters .filter-row { gap: 16px; }
.catalog-filters :deep(.el-select__placeholder) { color: #3c5273; }
.catalog-filters .el-select { width: clamp(106px, 12cqw, 152px); }
@container (max-width: 890px) {
  .catalog-filters .filter-row {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
  .catalog-filters .search-input { grid-column: span 2; max-width: none; }
  .catalog-filters .el-select { width: 100%; min-width: 0; }
}
.problem-list .count-badge {
  display: inline-block;
  margin: 0;
  padding: 0;
  background: transparent;
  color: var(--muted);
  font: 500 14px var(--mono);
  animation: page-enter .2s var(--ease-out);
}
.count-badge::before { content: "/ "; color: #9aaec9; }
.problem-list .table-title { font-size: 15px; font-weight: 600; color: var(--ink); }
.problem-list .table-sub {
  margin-top: 3px;
  font: 12px/1.45 var(--mono);
  color: var(--muted);
}
.problem-list .status-label, .problem-list .catalog-type { font-size: 13px; }
.clickable-row { transition: background-color .15s; }
.clickable-row:hover, .clickable-row:focus-within { background: #f5f8ff; }
.clickable-row:hover .table-title, .in-progress { color: var(--blue); }
.catalog-tag {
  margin: 0 0 0 10px;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--secondary);
  font: 12px/1.45 Inter, "PingFang SC", sans-serif;
}
.catalog-tag::before {
  content: "";
  display: inline-block;
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: #b7c6dd;
  vertical-align: 3px;
  margin-right: 10px;
}
.catalog-type { border: 0; padding: 3px 0; color: inherit; font: inherit; background: transparent; }
:is(.catalog-type, .catalog-tag):is(:hover, :focus-visible, [aria-pressed="true"]) { color: var(--blue); text-decoration: underline; text-underline-offset: 4px; }
@media (max-width: 760px) {
  .page-main .catalog-filters { margin-bottom: 7px; }
  .catalog-filters .filter-row { grid-template-columns: minmax(0, 1fr) auto; gap: 8px 12px; }
  .catalog-filters .search-input { grid-column: auto; }
  .filter-toggle { display: inline-flex; min-height: 44px; padding-inline: 3px; }
  #catalog-options { display: none; }
  #catalog-options.expanded {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .active-filters { display: flex; flex-wrap: wrap; gap: 0 14px; }
  .active-filters button { min-height: 36px; font-size: 13px; overflow-wrap: anywhere; }
  .problem-list .panel-heading { padding-block: 9px 12px; }
  .problem-list table, .problem-list tbody { display: block; min-width: 0; }
  .problem-list thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .problem-list .clickable-row {
    display: grid;
    grid-template-columns: auto 1fr auto;
    align-items: center;
    gap: 6px 12px;
    padding: 11px 0;
    border-top: 1px solid var(--line);
  }
  .problem-list .clickable-row td { display: block; padding: 0; border: none; }
  .problem-list .clickable-row td:first-child { grid-column: 1 / -1; }
  .problem-list .table-sub { line-height: 1.7; }
  .catalog-tag { padding-block: 4px; }
  .table-footer { padding: 10px; flex-wrap: wrap; }
}
</style>

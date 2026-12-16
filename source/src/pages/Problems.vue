<script setup lang="ts">
import { openWorkspaceWindow, workspacePath } from "../workspaceWindow";
import { ref, computed, watch } from "vue";
import { useRouter, useRoute } from "vue-router";
import { state } from "../store";
import type { Problem } from "../types";
import { taskTypes } from "../data";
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
const stacks = computed(() => [...new Set(state.problems.map(p => p.stack))]);
function completion(p: Problem) {
  if (p.solved) return "已完成";
  if (p.draftAt || p.attempts) return "进行中";
  return "未开始";
}
const keyword = computed(() => query.value.trim().toLowerCase());
const filtered = computed(() =>
  state.problems.filter(
    (p) =>
      p.status === "已发布" &&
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
  ...new Set(state.problems.flatMap((p) => p.tags)),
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
  <div class="page-heading">
    <div>
      <h1>探索题库</h1>
    </div>
    <el-button @click="router.push('/banks')"
      ><Icon name="folder" :size="16" />管理我的题库</el-button
    >
  </div>
  <div class="problem-type-grid">
    <button
      v-for="(t, i) in taskTypes"
      :key="t"
      :class="{ active: type === t }"
      @click="type = type === t ? '' : t"
    >
      <span class="icon-tile"
        ><Icon :name="['code', 'settings', 'list', 'shield'][i]" :size="21"
      /></span>
      <div>
        <b>{{ t }}</b
        ><small
          >{{ state.problems.filter((p) => p.type === t).length }} 道题目</small
        >
      </div>
      <Icon name="diagonal" :size="16" />
    </button>
  </div>
  <section class="panel filter-panel">
    <div class="filter-row">
      <el-input
        v-model="query"
        placeholder="搜索题号、题目或关键词"
        clearable
        class="search-input"
        ><template #prefix
          ><Icon name="search" :size="16" /></template></el-input
      ><el-select
        v-model="difficulty"
        placeholder="全部难度"
        clearable
        aria-label="题目难度"
        ><el-option
          v-for="d in ['简单', '中等', '困难']"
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
        v-model="stack"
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
          全部题目 <span class="count-badge">{{ filtered.length }}</span>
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
                  {{ p.id }}
                  <button v-for="label in p.tags" :key="label" class="catalog-tag"
                    :aria-label="'筛选标签 ' + label" @click.stop="tag = label">{{ label }}</button>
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
                  :class="p.solved ? 'positive' : 'muted'"
                  ><Icon
                    :name="p.solved ? 'success' : 'circle'"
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
.catalog-tag { margin: 2px 0 2px 6px; padding: 1px 5px; border: 1px solid currentColor; border-radius: 4px; background: transparent; color: inherit; font-size: inherit; cursor: pointer; }
.catalog-tag:hover, .catalog-tag:focus-visible { color: var(--primary, #445bb5); }
</style>

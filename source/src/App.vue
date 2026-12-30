<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, nextTick, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import Icon from "./components/Icon.vue";
import { state, applyAccount } from "./store";
import { isMock } from "./services/api";
import { enterDemo } from "./services/accounts";
import ProfileAvatar from "./components/ProfileAvatar.vue";
import type { Role } from "./types";
const route = useRoute(),
  router = useRouter(),
  mobileNavOpen = ref(false),
  sidebarCollapsed = ref(localStorage.getItem("codelab-sidebar-collapsed") === "1"),
  mobile = window.matchMedia("(max-width: 760px)"),
  drawerMode = ref(mobile.matches),
  menuToggle = ref<HTMLButtonElement>(),
  drawerClose = ref<HTMLButtonElement>(),
  searchField = ref<HTMLInputElement>(),
  search = ref("");

const navigationVisible = computed(() => drawerMode.value ? mobileNavOpen.value : !sidebarCollapsed.value);
function toggleNavigation() {
  if (drawerMode.value) {
    mobileNavOpen.value = !mobileNavOpen.value;
    nextTick(() => (mobileNavOpen.value ? drawerClose : menuToggle).value?.focus());
  }
  else {
    sidebarCollapsed.value = !sidebarCollapsed.value;
    localStorage.setItem("codelab-sidebar-collapsed", sidebarCollapsed.value ? "1" : "0");
  }
}
function updateViewport() {
  drawerMode.value = mobile.matches;
  mobileNavOpen.value = false;
}
watch(() => route.fullPath, () => { mobileNavOpen.value = false; });
function shortcuts(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing) return;
  if (event.key === "Escape" && mobileNavOpen.value) {
    toggleNavigation();
  } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" &&
             searchField.value?.getClientRects().length && !(event.target as Element)?.closest?.('[role="dialog"]')) {
    event.preventDefault();
    searchField.value.focus();
    searchField.value.select();
  }
}
const shortcutLabel = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ K" : "Ctrl K";
const homeTitle = computed(() => state.role === "student" ? "个人主页" : "教学工作台");
const nav = computed(() => [
  {
    label: "工作空间",
    items: [
      { path: "/", text: homeTitle.value, icon: "dashboard" },
      { path: "/problems", text: "探索题库", icon: "book" },
      { path: "/exams", text: "考试中心", icon: "calendar" },
      { path: "/reports", text: "学习记录", icon: "chart" },
      { path: "/leaderboard", text: "排行榜", icon: "trophy" },
    ],
  },
  {
    label: "我的资源",
    items: [
      { path: "/classes", text: "我的班级", icon: "users" },
      { path: "/banks", text: "我的题库", icon: "folder" },
      { path: "/mock", text: "个人模拟", icon: "code" },
      { path: "/developer", text: "开放 API", icon: "key" },
    ],
  },
]);
const management = computed(() =>
  state.role === "student"
    ? []
    : [
        { path: "/exams/new", text: "组卷与发布", icon: "list" },
        { path: "/monitor", text: "运行监控", icon: "activity" },
        { path: "/grades", text: "成绩与复核", icon: "graduation" },
        ...(state.role === "admin"
          ? [
              { path: "/admin", text: "用户与权限", icon: "shield" },

            ]
          : []),
      ],
);
const roleName = computed(
  () => ({ student: "学生", teacher: "教师", admin: "管理员" })[state.role],
);
const displayName = computed(() => state.name);
function roleChange(event: Event) {
  const value = (event.target as HTMLSelectElement).value as Role;
  applyAccount(enterDemo(value));
  router.push("/");
  ElMessage.success(`已切换为${roleName.value}`);
}
function globalSearch() {
  router.push({ path: "/problems", query: { q: search.value.trim() || undefined } });
  search.value = "";
}
const storageError = () =>
  ElMessage.error("浏览器存储空间不足，请下载草稿后清理空间");
onMounted(() => {
  window.addEventListener("storage-error", storageError);
  mobile.addEventListener("change", updateViewport);
  window.addEventListener("keydown", shortcuts);
});
onBeforeUnmount(() => {
  window.removeEventListener("storage-error", storageError);
  mobile.removeEventListener("change", updateViewport);
  window.removeEventListener("keydown", shortcuts);
});
</script>
<template>
  <div v-if="route.path === '/login'" class="login-shell"><RouterView /></div>
  <main v-else-if="route.path.startsWith('/workspace/')" class="answer-window">
    <RouterView :key="route.fullPath" />
  </main>
  <div
    v-else
    class="app-shell"
    :class="{
      'sidebar-open': drawerMode && mobileNavOpen,
      'sidebar-collapsed': !drawerMode && sidebarCollapsed,
    }"
  >
    <div v-if="drawerMode && mobileNavOpen" class="nav-backdrop" @click="toggleNavigation" />
    <aside id="primary-navigation" class="sidebar" :inert="!navigationVisible" :aria-hidden="!navigationVisible">
      <button v-if="drawerMode" ref="drawerClose" class="icon-btn drawer-close" aria-label="关闭导航" @click="toggleNavigation"><Icon name="close" /></button>
      <RouterLink to="/" class="brand" @click="mobileNavOpen = false"
        ><img class="brand-mark" src="/codelab.svg" width="36" height="36" alt="" />
        <span>CodeLab</span></RouterLink>
      <nav aria-label="主导航">
        <div v-for="group in nav.filter(g => g.items.length)" :key="group.label" class="nav-group">
          <span class="nav-label">{{ group.label }}</span
          ><RouterLink
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-link"
            :class="{
              selected:
                route.path === item.path ||
                (item.path === '/reports' && route.path.startsWith('/reports/')) ||
                (item.path === '/exams' && route.path.startsWith('/exams/') && route.path !== '/exams/new') ||
                (item.path === '/banks' && route.path.startsWith('/problem-edit')),
            }"
            @click="mobileNavOpen = false"
            ><Icon :name="item.icon" /><span>{{ item.text }}</span
            ></RouterLink
          >
        </div>
        <div v-if="management.length" class="nav-group">
          <span class="nav-label">教学与平台管理</span
          ><RouterLink
            v-for="item in management"
            :key="item.path"
            :to="item.path"
            class="nav-link"
            :class="{ selected: route.path === item.path }"
            @click="mobileNavOpen = false"
            ><Icon :name="item.icon" /><span>{{ item.text }}</span></RouterLink
          >
          <a href="/settings/ai" class="nav-link"><Icon name="settings" /><span>AI 服务设置</span></a>
        </div>
      </nav>
      <div class="sidebar-bottom">
        <RouterLink to="/settings" class="profile-link" @click="mobileNavOpen = false"
          ><ProfileAvatar
            :name="displayName"
            :color="state.profile?.avatar"
            :size="34" />
          <span><b>{{ displayName }}</b
            ><small>{{ roleName }}</small></span
          ><Icon name="settings" :size="18"
        /></RouterLink>
      </div>
    </aside>
    <div class="main-shell" :inert="drawerMode && mobileNavOpen">
      <header class="topbar">
        <div class="breadcrumb">
          <button
            class="icon-btn sidebar-toggle" ref="menuToggle"
            :aria-label="navigationVisible ? '收起左侧导航' : '展开左侧导航'"
            :title="navigationVisible ? '收起左侧导航' : '展开左侧导航'"
            :aria-expanded="navigationVisible"
            aria-controls="primary-navigation"
            @click="toggleNavigation"
          >
            <Icon :name="navigationVisible ? 'sidebar-close' : 'sidebar-open'" /></button
          ><span>工作空间</span><Icon name="right" :size="14" /><b>{{
            route.name === "dashboard" ? homeTitle : route.meta.title
          }}</b>
        </div>
        <div class="topbar-actions">
          <form class="global-search" @submit.prevent="globalSearch">
            <Icon name="search" :size="16" /><input
              v-model="search"
              ref="searchField"
              type="search"
              aria-keyshortcuts="Control+k Meta+k"
              @keydown.esc.prevent="search = ''; searchField?.blur()"
              aria-label="全局搜索题目"
              placeholder="搜索题目、关键词…"
            /><kbd>{{ shortcutLabel }}</kbd>
          </form>
          <select v-if="isMock && state.profile?.demo" :value="state.role"
            class="role-select" aria-label="演示角色" @change="roleChange">
            <option value="student">学生视角</option>
            <option value="teacher">教师视角</option>
            <option value="admin">管理员视角</option>
          </select>
          <RouterLink to="/settings" aria-label="个人设置"
            ><ProfileAvatar
              :name="displayName"
              :color="state.profile?.avatar"
              :size="32"
          /></RouterLink>
        </div>
      </header>
      <main class="page-main">
        <RouterView :key="route.fullPath" />
      </main>
    </div>
  </div>
</template>

<style>
.answer-window { display:flex; flex-direction:column; height:100dvh; min-width:0 }
.answer-window > .work-toolbar, .answer-window > .work-notice { flex:none }
.answer-window .work-toolbar { flex-wrap:wrap }
.answer-window .work-toolbar > div { min-width:0; flex-wrap:wrap }
.answer-window .work-toolbar .el-select { display:inline-block }
@media (max-width:760px) {
  .answer-window { min-height: 460px; }
}
</style>

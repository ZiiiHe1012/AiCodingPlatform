<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import Icon from "./components/Icon.vue";
import NavIcon from "./components/NavIcon.vue";
import { state, applyAccount } from "./store";
import { isMock } from "./services/api";
import { loadingPage } from "./router";
import { enterDemo } from "./services/accounts";
import ProfileAvatar from "./components/ProfileAvatar.vue";
import type { Role } from "./types";
const route = useRoute(),
  router = useRouter(),
  mobileNavOpen = ref(false),
  sidebarCollapsed = ref(localStorage.getItem("codelab-sidebar-collapsed") === "1"),
  viewportWidth = ref(window.innerWidth),
  search = ref("");
const drawerMode = computed(() => viewportWidth.value <= 760);
const drawerOpen = computed(() => drawerMode.value && mobileNavOpen.value);
const navigationVisible = computed(() => drawerMode.value ? drawerOpen.value : !sidebarCollapsed.value);
const menuButton = ref<HTMLButtonElement>();
const closeButton = ref<HTMLButtonElement>();
watch(drawerMode, () => { mobileNavOpen.value = false; });
watch(drawerOpen, open => {
  const button = open ? closeButton : menuButton;
  button.value?.focus({ preventScroll: true });
}, { flush: "post" });
function toggleNavigation() {
  if (drawerMode.value) mobileNavOpen.value = !mobileNavOpen.value;
  else {
    sidebarCollapsed.value = !sidebarCollapsed.value;
    localStorage.setItem("codelab-sidebar-collapsed", sidebarCollapsed.value ? "1" : "0");
  }
}
const updateViewport = () => { viewportWidth.value = window.innerWidth; };
const homeTitle = computed(() => state.role === "student" ? "个人主页" : "教学工作台");
const nav = computed(() => [
  {
    label: "工作空间",
    management: false,
    items: [
      { path: "/problems", text: "探索题库", icon: "book" },
      { path: "/exams", text: "考试中心", icon: "calendar" },
      { path: "/reports", text: "学习记录", icon: "chart" },
      { path: "/leaderboard", text: "排行榜", icon: "trophy" },
    ],
  },
  {
    label: "我的资源",
    management: false,
    items: [
      { path: "/classes", text: "我的班级", icon: "users" },
      { path: "/banks", text: "我的题库", icon: "folder" },
      { path: "/mock", text: "个人模拟", icon: "code" },
      { path: "/developer", text: "开放 API", icon: "key" },
    ],
  },
  ...(state.role === "student" ? [] : [{
    label: "教学与平台管理",
    management: true,
    items: [
      { path: "/exams/new", text: "组卷与发布", icon: "list" },
      { path: "/monitor", text: "运行监控", icon: "activity" },
      { path: "/grades", text: "成绩与复核", icon: "graduation" },
      ...(state.role === "admin" ? [{ path: "/admin", text: "用户与权限", icon: "shield" }] : []),
    ],
  }]),
]);
const navPath = computed(() => {
  if (route.path.startsWith("/reports/")) return "/reports";
  if (route.name === "discussion") return "/classes";
  if (route.path === "/developer/docs") return "/developer";
  if (route.path.startsWith("/exams/") && route.path !== "/exams/new") return "/exams";
  if (route.path.startsWith("/problem-edit")) return "/banks";
  return route.path;
});
const roleName = computed(
  () => ({ student: "学生", teacher: "教师", admin: "管理员" })[state.role],
);
const displayName = computed(() => state.name);
function roleChange(value: Role) {
  applyAccount(enterDemo(value));
  router.push("/");
  ElMessage.success(`已切换为${roleName.value}`);
}
function globalSearch() {
  router.push({ path: "/problems", query: { q: search.value } });
  search.value = "";
}
const storageError = () =>
  ElMessage.error("浏览器存储空间不足，请下载草稿后清理空间");
onMounted(() => {
  window.addEventListener("storage-error", storageError);
  window.addEventListener("resize", updateViewport);
});
onBeforeUnmount(() => {
  window.removeEventListener("storage-error", storageError);
  window.removeEventListener("resize", updateViewport);
});
</script>
<template>
  <div v-if="loadingPage" class="route-progress" role="progressbar" aria-label="正在加载页面" />
  <div v-if="route.path === '/login'" class="login-shell"><RouterView /></div>
  <main v-else-if="route.path.startsWith('/workspace/')" class="answer-window">
    <RouterView :key="route.fullPath" />
  </main>
  <div
    v-else
    class="app-shell"
    :class="{
      'sidebar-open': drawerOpen,
      'sidebar-collapsed': !drawerMode && sidebarCollapsed,
    }"
  >
    <Transition name="scrim">
      <div v-if="drawerOpen" class="nav-backdrop" @click="mobileNavOpen = false" />
    </Transition>
    <aside
      id="primary-navigation"
      class="sidebar"
      :class="{ 'has-management': state.role !== 'student' }"
      :inert="!navigationVisible"
      :aria-hidden="!navigationVisible"
      @keydown.esc="mobileNavOpen = false"
    >
      <div class="sidebar-heading">
        <RouterLink to="/" class="brand" @click="mobileNavOpen = false">
          <img class="brand-mark" src="/codelab.svg" alt="" />CodeLab
        </RouterLink>
        <button
          v-if="drawerMode"
          ref="closeButton"
          class="icon-btn"
          aria-label="关闭导航"
          @click="mobileNavOpen = false"
        >
          <Icon name="close" :size="20" />
        </button>
      </div>
      <nav aria-label="主导航">
        <RouterLink to="/" class="nav-home" exact-active-class="selected" @click="mobileNavOpen = false">
          <NavIcon name="home" />
          <span>{{ homeTitle }}</span>
          <Icon name="right" :size="16" />
        </RouterLink>
        <div v-for="group in nav" :key="group.label" class="nav-group">
          <span class="nav-label">{{ group.label }}</span>
          <RouterLink
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-link"
            @click="mobileNavOpen = false"
            :class="{ selected: navPath === item.path }"
            :aria-current="navPath === item.path ? 'page' : undefined"
          >
            <NavIcon :name="item.icon" />
            <span>{{ item.text }}</span>
          </RouterLink>
          <a v-if="group.management" href="/settings/ai" class="nav-link" @click="mobileNavOpen = false">
            <NavIcon name="ai" />
            <span>AI 服务设置</span>
          </a>
        </div>
      </nav>
      <div class="sidebar-bottom">
        <RouterLink
          to="/settings"
          class="profile-link"
          :class="{ selected: route.path === '/settings/edit' }"
          exact-active-class="selected"
          title="个人设置"
          @click="mobileNavOpen = false"
        >
          <ProfileAvatar :name="displayName" :avatar="state.profile?.avatar" :size="34" />
          <span>
            <b>{{ displayName }}</b>
            <small>{{ roleName }}</small>
          </span>
          <Icon name="settings" :size="18" />
        </RouterLink>
      </div>
    </aside>
    <div class="main-shell" :inert="drawerOpen">
      <header class="topbar">
        <div class="breadcrumb">
          <button
            ref="menuButton"
            class="icon-btn sidebar-toggle"
            :aria-label="navigationVisible ? '收起左侧导航' : '展开左侧导航'"
            :title="navigationVisible ? '收起左侧导航' : '展开左侧导航'"
            :aria-expanded="navigationVisible"
            aria-controls="primary-navigation"
            @click="toggleNavigation"
          >
            <Icon :name="drawerMode ? 'menu' : navigationVisible ? 'sidebar-close' : 'sidebar-open'" /></button
          ><span>工作空间</span><Icon name="right" :size="14" /><b>{{
            route.name === "dashboard" ? homeTitle : route.meta.title
          }}</b>
        </div>
        <div class="topbar-actions">
          <form class="global-search" @submit.prevent="globalSearch">
            <Icon name="search" :size="16" /><input
              v-model="search"
              aria-label="全局搜索题目"
              placeholder="搜索题目、关键词…"
            /><kbd>↵</kbd>
          </form>
          <el-select
            v-if="isMock && state.profile?.demo"
            :model-value="state.role"
            class="role-select"
            aria-label="演示角色"
            @change="roleChange"
            ><el-option label="学生视角" value="student" /><el-option
              label="教师视角"
              value="teacher" /><el-option
              label="管理员视角"
              value="admin" /></el-select
          ><RouterLink to="/settings" aria-label="个人设置"
            ><ProfileAvatar
              :name="displayName"
              :avatar="state.profile?.avatar"
              :size="32"
          /></RouterLink>
        </div>
      </header>
      <main :key="route.name === 'reports' ? route.name : route.path === '/developer/docs' ? route.path : route.fullPath" class="page-main">
        <RouterView />
      </main>
    </div>
  </div>
</template>

<style>
.answer-window { display:flex; flex-direction:column; height:100dvh; min-width:0 }
.answer-window > .work-toolbar, .answer-window > .work-notice { flex:none }
.answer-window .work-toolbar { flex-wrap:wrap }
.answer-window .work-toolbar > div { min-width:0; flex-wrap:nowrap; width:auto }
.answer-window .work-toolbar .el-select { display:inline-block }
</style>

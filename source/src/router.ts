import { ref } from "vue";
import { createRouter, createWebHistory, type RouteLocationNormalized } from "vue-router";
import { state, applyAccount } from "./store";
import { currentProfile } from "./services/accounts";
import { platform } from "./services/platform";
const routes = [
  {
    path: "/",
    name: "dashboard",
    component: () => import("./pages/Dashboard.vue"),
    meta: { title: "个人主页" },
  },
  {
    path: "/login",
    name: "login",
    component: () => import("./pages/Account.vue"),
    meta: { title: "账户登录" },
  },
  {
    path: "/settings",
    component: () => import("./pages/Settings.vue"),
    meta: { title: "个人设置" },
  },
  {
    path: "/settings/edit",
    component: () => import("./pages/Settings.vue"),
    props: { editing: true },
    meta: { title: "编辑资料" },
  },
  {
    path: "/problems",
    component: () => import("./pages/Problems.vue"),
    meta: { title: "探索题库" },
  },
  {
    path: "/workspace/exam/:examId",
    name: "exam-overview",
    component: () => import("./pages/ExamOverview.vue"),
    meta: { title: "试卷总览" },
  },
  {
    path: "/workspace/:id",
    name: "workspace",
    component: () => import("./pages/Workspace.vue"),
    meta: { title: "编程工作台" },
  },
  {
    path: "/reports/:id?",
    name: "reports",
    component: () => import("./pages/Report.vue"),
    meta: { title: "成绩报告" },
  },
  {
    path: "/classes",
    component: () => import("./pages/Classes.vue"),
    meta: { title: "我的班级" },
  },
  {
    path: "/classes/:room/discussions/:id",
    name: "discussion",
    component: () => import("./pages/Discussion.vue"),
    meta: { title: "班级讨论" },
  },
  {
    path: "/exams",
    component: () => import("./pages/Exams.vue"),
    meta: { title: "考试中心" },
  },
  {
    path: "/exams/new",
    component: () => import("./pages/ExamBuilder.vue"),
    meta: { title: "创建考试", roles: ["teacher", "admin"] },
  },
  {
    path: "/exams/:id",
    component: () => import("./pages/ExamDetail.vue"),
    meta: { title: "考试详情" },
  },
  {
    path: "/grades",
    component: () => import("./pages/Grades.vue"),
    meta: { title: "班级成绩", roles: ["teacher", "admin"] },
  },
  {
    path: "/banks",
    component: () => import("./pages/Banks.vue"),
    meta: { title: "我的题库" },
  },
  {
    path: "/problem-edit/:id?",
    component: () => import("./pages/ProblemEditor.vue"),
    meta: { title: "题目编辑" },
  },
  {
    path: "/mock",
    component: () => import("./pages/ExamBuilder.vue"),
    meta: { title: "个人模拟" },
  },
  {
    path: "/leaderboard",
    component: () => import("./pages/Leaderboard.vue"),
    meta: { title: "排行榜" },
  },
  {
    path: "/admin",
    component: () => import("./pages/Admin.vue"),
    meta: { title: "用户与权限", roles: ["admin"] },
  },
  {
    path: "/developer",
    component: () => import("./pages/Developer.vue"),
    meta: { title: "开放 API" },
  },
  {
    path: "/developer/docs",
    component: () => import("./pages/ApiDocs.vue"),
    meta: { title: "API 文档" },
  },
  {
    path: "/monitor",
    component: () => import("./pages/Monitor.vue"),
    meta: { title: "运行监控", roles: ["teacher","admin"] },
  },
  { path: "/profile", redirect: "/" },
  { path: "/:pathMatch(.*)*", redirect: "/" },
];
export const router = createRouter({
  history: createWebHistory(),
  routes,
  async scrollBehavior(to, from) {
    if (to.name === "exam-overview") return false;
    if (to.path === "/classes" && to.query.tab === "discussion") return false;
    if (to.path === "/developer/docs" && to.hash) {
      // On a direct link the app mounts after router.isReady().
      await new Promise(requestAnimationFrame);
      const section = document.getElementById(to.hash.slice(1));
      if (section?.matches(".docs section")) return { el: section, top: 24 };
    }
    if (["/problems", "/exams", "/banks", "/grades"].includes(to.path)) return false;
    if (to.name === "reports" && from.name === "reports")
      return (document.querySelector(".report-layout")?.getBoundingClientRect().top ?? 0) < 0
        ? { el: ".report-layout", top: 12 } : false;
    return { top: 0 };
  },
});
export const loadingPage = ref(false);
let pending: RouteLocationNormalized | undefined;
let loadingTimer: number;
function finishNavigation(to: RouteLocationNormalized) {
  if (pending !== to) return;
  clearTimeout(loadingTimer);
  pending = undefined;
  loadingPage.value = false;
}
router.afterEach(finishNavigation);
router.onError((_, to) => finishNavigation(to));
router.beforeEach((to) => {
  if (to.name === "workspace") void import("./components/CodeEditor.vue").catch(() => {});
  pending = to;
  clearTimeout(loadingTimer);
  loadingTimer = window.setTimeout(() => { loadingPage.value = true; }, 160);
});
// Let the outgoing editor finish saving against its own question before replacing the snapshot.
router.beforeResolve(async (to) => {
  applyAccount(platform ? await platform.route(to, null) : currentProfile());
  if (!state.loggedIn && to.path !== "/login")
    return { path: "/login", query: { redirect: to.fullPath } };
  if (state.loggedIn && to.path === "/login") return "/";
  const roles = to.meta.roles as string[] | undefined;
  if (roles && !roles.includes(state.role)) return "/";
  document.title = `${to.name === "dashboard" && state.role !== "student" ? "教学工作台" : to.meta.title || "个人主页"} · CodeLab`;
});

<script setup lang="ts">
import LoadState from "../components/LoadState.vue";
import PageHeading from "../components/PageHeading.vue";
import { ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useRouter } from "vue-router";
import { state } from "../store";
import { formatTime } from "../domain";
import { request } from "../services/api";
import { errorText, showError } from "../services/management";
import type { Audit, Role } from "../types";
import Icon from "../components/Icon.vue";
type AdminUser = { id:string; username:string; name:string; role:Role; enabled:boolean };
const loadError = ref("");
const router = useRouter();
const tab = ref("用户管理");
const search = ref("");
const users = ref<AdminUser[]>([]);
const audits = ref<Audit[]>([]);
const loading = ref(true);
const table = ref<HTMLElement>();
const nextPage = ref(0);
let revision = 0;

async function load(page = 1) {
  const current = ++revision;
  nextPage.value = 0;
  loadError.value = "";
  loading.value = page === 1;
  async function read<T>(path: string, rows: T[]) {
    const result = await request<{items: T[]; total: number}>(
      "GET", "/admin/" + path + "page=" + page + "&page_size=50",
    );
    if (current !== revision) return;
    if (page === 1) rows.length = 0;
    rows.push(...result.items);
    if (result.items.length && rows.length < result.total) nextPage.value = page + 1;
  }
  try {
    if (tab.value === "用户管理") await read("users?search=" + encodeURIComponent(search.value.trim()) + "&", users.value);
    if (tab.value === "操作审计") await read("audits?", audits.value);
  } catch (e) {
    if (current === revision) loadError.value = errorText(e);
  } finally {
    if (current === revision) loading.value = false;
  }
}
watch([table, nextPage], ([body, page], _, cleanup) => {
  if (!page || !body?.lastElementChild) return;
  const observer = new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting && page === nextPage.value) void load(page);
  }, { rootMargin: "300px" });
  observer.observe(body.lastElementChild);
  cleanup(() => observer.disconnect());
}, { flush: "post" });
async function change(id: string, mode: "role" | "status") {
  const u = users.value.find(a => a.id === id);
  if (!u) return;
  try {
    const { value } = await ElMessageBox.prompt(
      u.name + "（" + u.username + "）",
      mode === "role" ? (u.role === "teacher" ? "撤销教师权限" : "授予教师权限") : (u.enabled ? "禁用账户" : "启用账户"),
      { inputPlaceholder: "填写操作原因", inputValidator: (v) => !!v?.trim() || "必须填写原因" },
    );
    const values = mode === "role" ? {role:u.role === "teacher" ? "student" : "teacher"} : {enabled:!u.enabled};
    const updated = await request<Partial<AdminUser>>("PATCH", "/admin/users/" + encodeURIComponent(id) + "/" + mode,
      {...values, reason:value.trim()});
    Object.assign(u, updated);
    ElMessage.success("变更已保存");
  } catch (e) { showError(e); }
}
watch([tab, search], ([t], [previous], cleanup) => {
  if (t !== previous) return void load();
  revision++;
  nextPage.value = 0;
  const timer = setTimeout(load, 180);
  cleanup(() => clearTimeout(timer));
}, { immediate: true });
</script>
<template>
  <PageHeading scene="shield" compact>
    <div>
      <h1>用户权限与内容审核</h1>
    </div>
  </PageHeading>
  <section class="panel">
    <div class="panel-heading">
      <div class="tab-row flush">
        <button
          v-for="t in ['用户管理', '内置题审核', '操作审计']"
          :key="t"
          :class="{ active: tab === t }"
          :aria-pressed="tab === t"
          @click="tab = t"
        >
          {{ t }}
        </button>
      </div>
      <el-input
        v-if="tab === '用户管理'"
        v-model="search"
        placeholder="搜索账号、用户编号或昵称"
        style="width: 260px"
        clearable
      />
    </div>
    <LoadState v-if="loading || loadError" :error="loadError" @retry="load()" />
    <template v-else-if="tab === '用户管理'"
      ><div class="table-scroll">
        <table class="stacked-table">
          <thead>
            <tr>
              <th>用户</th>
              <th>用户编号</th>
              <th>当前角色</th>
              <th>账户状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody ref="table">
            <tr v-for="u in users" :key="u.id">
              <td>
                <span class="person-cell"
                  ><span class="avatar small">{{ u.name[0] }}</span
                  >{{ u.name }}</span
                >
              </td>
              <td data-label="用户编号" class="mono">{{ u.id }}</td>
              <td data-label="当前角色">
                <span
                  class="user-role"
                  :class="u.role"
                  >{{
                    { student: "普通用户", teacher: "教师", admin: "管理员" }[
                      u.role
                    ]
                  }}</span
                >
              </td>
              <td data-label="账户状态">
                <span class="user-state" :class="{ enabled: u.enabled }">{{
                  u.enabled ? "已启用" : "已禁用"
                }}</span>
              </td>
              <td data-label="操作">
                <div class="button-row">
                  <button class="text-link" :disabled="u.id === 'builtin-teacher' || u.id === 'builtin-admin' || u.role === 'admin'" @click="change(u.id, 'role')">
                    {{ u.role === "teacher" ? "撤销教师" : "授予教师" }}</button
                  ><button
                    class="text-link"
                    :class="u.enabled ? 'danger' : ''"
                    :disabled="u.id === 'builtin-teacher' || u.id === 'builtin-admin'" @click="change(u.id, 'status')"
                  >
                    {{ u.enabled ? "禁用" : "启用" }}
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <el-empty v-if="!users.length" description="没有匹配的用户">
          <el-button v-if="search" @click="search = ''">清除搜索</el-button>
        </el-empty>
      </div> </template
    ><template v-else-if="tab === '内置题审核'"
      ><table class="stacked-table">
        <thead>
          <tr>
            <th>题目</th>
            <th>版本</th>
            <th>来源</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="p in state.problems.filter((p) => p.bank === '内置题库')"
            :key="p.id"
          >
            <td>{{ p.title }}</td>
            <td class="mono" data-label="版本">{{ p.version }}</td>
            <td data-label="来源">{{ p.source }}</td>
            <td data-label="状态">
              <span class="tag green">{{ p.status }}</span>
            </td>
            <td data-label="操作">
              <button
                class="text-link"
                @click="router.push('/problem-edit/' + p.id)"
              >
                查看与维护
              </button>
            </td>
          </tr>
        </tbody>
      </table></template
    ><template v-else-if="tab === '操作审计'"
      ><table class="stacked-table">
        <thead>
          <tr>
            <th>操作时间</th>
            <th>操作人</th>
            <th>动作</th>
            <th>原因与变更记录</th>
          </tr>
        </thead>
        <tbody ref="table">
          <tr v-for="a in audits" :key="a.id">
            <td data-label="操作时间">{{ formatTime(a.time) }}</td>
            <td data-label="操作人">{{ a.actor }}</td>
            <td data-label="动作">{{ a.action }}</td>
            <td data-label="原因与变更记录">{{ a.reason }}</td>
          </tr>
        </tbody>
      </table>
      <el-empty
        v-if="!audits.length"
        description="还没有管理操作，变更后将在这里留下记录"
      />
    </template>
  </section>
</template>

<style scoped>
.user-role { color: var(--secondary); }
.user-role.teacher { color: #2451c1; }
.user-role.admin { color: #985604; }
.user-state { display: inline-flex; gap: 7px; align-items: center; color: var(--muted); }
.user-state::before { content: ""; width: 6px; height: 6px; background: #9eacc1; border-radius: 50%; }
.user-state.enabled { color: #097765; }
.user-state.enabled::before { background: var(--mint); }
</style>

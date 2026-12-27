<script setup lang="ts">
import PageHeading from "../components/PageHeading.vue";
import { ref, computed, onMounted, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useRouter } from "vue-router";
import { state } from "../store";
import { formatTime } from "../domain";
import { request } from "../services/api";
import { allPages, showError } from "../services/management";
import type { Audit, Role } from "../types";
import Icon from "../components/Icon.vue";
type AdminUser = { id:string; username:string; name:string; role:Role; enabled:boolean };
const router = useRouter();
const tab = ref("用户管理");
const search = ref("");
const accounts = ref<AdminUser[]>([]);
const audits = ref<Audit[]>([]);
const users = computed(() => {
  const q = search.value.trim().toLowerCase();
  return accounts.value.filter(u => (u.username + " " + u.name + " " + u.id).toLowerCase().includes(q));
});
async function loadUsers() {
  try { accounts.value = await allPages<AdminUser>("/admin/users"); } catch (e) { showError(e); }
}
async function loadAudits() {
  try { audits.value = await allPages<Audit>("/admin/audits"); } catch (e) { showError(e); }
}
async function change(id: string, mode: "role" | "status") {
  const u = accounts.value.find(a => a.id === id);
  if (!u) return;
  try {
    const { value } = await ElMessageBox.prompt(
      mode === "role" ? "请输入角色变更原因" : "请输入账户状态变更原因", "操作原因",
      { inputValidator: (v) => !!v.trim() || "必须填写原因" },
    );
    const values = mode === "role" ? {role:u.role === "teacher" ? "student" : "teacher"} : {enabled:!u.enabled};
    await request("PATCH", "/admin/users/" + encodeURIComponent(id) + "/" + mode, {...values,reason:value.trim()});
    await loadUsers();
    ElMessage.success("变更已保存");
  } catch (e) { showError(e); }
}
onMounted(loadUsers);
watch(tab, t => { if (t === "操作审计") void loadAudits(); });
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
    <template v-if="tab === '用户管理'"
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
          <tbody>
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
                  class="tag"
                  :class="
                    u.role === 'admin'
                      ? 'orange'
                      : u.role === 'teacher'
                        ? 'blue'
                        : 'gray'
                  "
                  >{{
                    { student: "普通用户", teacher: "教师", admin: "管理员" }[
                      u.role
                    ]
                  }}</span
                >
              </td>
              <td data-label="账户状态">
                <span class="tag" :class="u.enabled ? 'green' : 'gray'">{{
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
      </div> </template
    ><template v-if="tab === '内置题审核'"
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
            <td data-label="版本">{{ p.version }}</td>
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
    ><template v-if="tab === '操作审计'"
      ><table class="stacked-table">
        <thead>
          <tr>
            <th>操作时间</th>
            <th>操作人</th>
            <th>动作</th>
            <th>原因与变更记录</th>
          </tr>
        </thead>
        <tbody>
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
    /></template>
  </section>
</template>

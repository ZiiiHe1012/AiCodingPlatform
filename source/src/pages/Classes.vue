<script setup lang="ts">
import { MessageCircle } from "lucide-vue-next";
import PageHeading from "../components/PageHeading.vue";
import { ref, computed, onMounted, onBeforeUnmount } from "vue";
import { useRouter, useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { backend } from "../services/contracts";
import { state, userId } from "../store";
import { request } from "../services/api";
import { discussionPath } from "../services/discussions";
import DiscussionBoard from "../components/DiscussionBoard.vue";
import { formatTime } from "../domain";
import Icon from "../components/Icon.vue";
const router = useRouter(),
  route = useRoute(),
  dialog = ref(route.query.new === "1"),
  name = ref(""),
  invite = ref(""),
  selectedId = computed(() => String(route.query.room || state.classes[0]?.id || "")),
  memberSearch = ref(""),
  importDialog = ref(false),
  csv = ref(""),
  importErrors = ref<string[]>([]);
const teacher = computed(() => state.role !== "student"),
  selected = computed(() =>
    state.classes.find((c) => c.id === selectedId.value),
  ),
  managing = computed(() => teacher.value && !!selected.value?.code),
  members = computed(
    () =>
      selected.value?.members.filter((m) =>
        `${m.id}${m.name}`.includes(memberSearch.value),
      ) || [],
  );
function showError(error: unknown) {
  if (error instanceof Error) ElMessage.error(error.message);
}
async function refreshClasses() {
  state.classes = await backend.classes.list();
}
async function create() {
  if (!name.value.trim()) return ElMessage.warning("请输入班级名称");
  try {
    const room = await backend.classes.create(name.value.trim());
    await router.replace({ path: "/classes", query: { room: room.id } });
    dialog.value = false;
    name.value = "";
    ElMessage.success("班级已创建");
  } catch (error) { showError(error); }
}
async function join() {
  try {
    const code = invite.value.trim();
    const info = await backend.classes.joinPreview(code);
    await ElMessageBox.confirm(`班级：${info.class_name}，教师：${info.teacher_nickname}。确认加入？`, "确认班级");
    const room = await backend.classes.join(code);
    await router.replace({ path: "/classes", query: { room: room.id } });
    dialog.value = false;
    ElMessage.success("已加入班级");
  } catch (error) { showError(error); }
}
async function copyCode(code: string) {
  try {
    await navigator.clipboard.writeText(code);
    ElMessage.success("邀请码已复制");
  } catch {
    ElMessage.warning("无法访问剪贴板，请选中邀请码手动复制");
  }
}
async function resetCode() {
  try {
    await ElMessageBox.confirm("旧邀请码将失效，已冻结考试名单仍然有效。", "重置邀请码");
    await backend.classes.resetCode(selectedId.value);
    await refreshClasses();
  } catch (error) { showError(error); }
}
async function remove(id: string) {
  try {
    await ElMessageBox.confirm("确认将此成员移出班级？", "移除成员", { type:"warning" });
    await backend.classes.removeMember(selectedId.value, id);
    await refreshClasses();
  } catch (error) { showError(error); }
}
async function importMembers() {
  if (!csv.value.trim()) return;
  try {
    const result = await backend.classes.importMembers(selectedId.value, csv.value.trim().split(/\r?\n/));
    importErrors.value = result.errors.map(e => `第 ${e.line} 行：${e.message}`);
    if (importErrors.value.length) return;
    await refreshClasses();
    importDialog.value = false;
    csv.value = "";
    ElMessage.success(`已导入 ${result.imported} 人，重复 ${result.duplicates} 人。`);
  } catch (error) { showError(error); }
}
async function renameClass() {
  try {
    const { value } = await ElMessageBox.prompt("请输入新的班级名称","修改班级名称",{inputValue:selected.value?.name});
    await backend.classes.update(selectedId.value,{name:value.trim()});
    await refreshClasses();
  } catch (error) { showError(error); }
}
async function archiveClass() {
  try {
    await ElMessageBox.confirm("归档后将关闭加入和导入成员，班级讨论仅可阅读。","归档班级");
    await backend.classes.update(selectedId.value,{archived:true});
    await refreshClasses();
  } catch (error) { showError(error); }
}
const roomExams = computed(() => state.exams.filter(exam => exam.classId
  ? exam.classId === selectedId.value
  : exam.className === selected.value?.name));
const tab = route.query.tab === "discussion" ? "discussion"
  : route.query.tab === "exams" || !managing.value ? "exams" : "members";
function switchTab(next: string, room = selectedId.value) {
  router.replace({ path: "/classes", query: { room, tab: next } });
}
const unread = ref(false);
const readKey = computed(() => "codelab-discussions:" + userId() + ":" + selectedId.value);
async function checkUnread() {
  const id = selectedId.value;
  if (!selected.value || tab === "discussion") return;
  try {
    const { latest } = await request<{latest: string | null}>("GET", discussionPath(id) + "?activity=1");
    unread.value = !!latest && latest > (localStorage.getItem(readKey.value) || "");
  } catch { /* The unread hint is optional when storage or the network is unavailable. */ }
}
onMounted(() => {
  void checkUnread();
  window.addEventListener("focus", checkUnread);
});
onBeforeUnmount(() => window.removeEventListener("focus", checkUnread));
</script>
<template>
  <PageHeading scene="class" class="class-heading" compact>
    <div v-if="selected" class="room-header">
      <div class="room-title">
        <h1>{{ selected.name }}</h1>
        <span class="tag" :class="selected.archived ? 'gray' : 'green'">{{ selected.archived ? "已归档" : "进行中" }}</span>
        <el-dropdown v-if="state.classes.length > 1" trigger="click" :max-height="300">
          <button class="switch-room">切换班级<Icon name="down" :size="14" /></button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="room in state.classes" :key="room.id" @click="switchTab(tab, room.id)">
                <span class="room-option" :class="{ current: room.id === selectedId }">
                  {{ room.name }}{{ room.archived ? " · 已归档" : "" }}
                </span>
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
      <div class="room-summary">
        <span><Icon name="graduation" :size="17" />{{ selected.teacher }}</span>
        <span><Icon name="users" :size="16" />{{ selected.memberCount ?? selected.members.length }} 位成员</span>
        <span><Icon name="calendar" :size="16" />{{ roomExams.length }} 场考试</span>
      </div>
    </div>
    <template v-else>
      <h1>{{ teacher ? "班级管理" : "我的班级" }}</h1>
      <el-button type="primary" @click="dialog = true">
        <Icon name="plus" :size="16" />{{ teacher ? "创建班级" : "通过邀请码加入" }}
      </el-button>
    </template>
  </PageHeading>
  <section v-if="selected" class="panel class-details">
    <div class="section-nav">
      <div class="tab-row class-sections" aria-label="班级栏目">
        <button v-if="managing" :aria-pressed="tab === 'members'" :class="{ active: tab === 'members' }"
          @click="switchTab('members')"><Icon name="users" :size="17" />班级成员</button>
        <button :aria-pressed="tab === 'exams'" :class="{ active: tab === 'exams' }"
          @click="switchTab('exams')"><Icon name="calendar" :size="17" />考试安排</button>
        <button :aria-pressed="tab === 'discussion'" :class="{ active: tab === 'discussion' }"
          @click="switchTab('discussion')"><MessageCircle :size="17" />班级讨论<span v-if="unread" class="discussion-dot" role="img" aria-label="有新讨论" /></button>
      </div>
      <el-button class="join-room" :aria-label="teacher ? '创建班级' : '通过邀请码加入'" @click="dialog = true">
        <Icon name="plus" :size="16" />{{ teacher ? "创建班级" : "加入班级" }}
      </el-button>
    </div>
    <div v-if="tab === 'members' && !selected.archived" class="invite-strip">
      <span><Icon name="key" :size="18" />班级邀请码</span>
      <b>{{ selected.code }}</b>
      <div>
        <button class="text-link" @click="copyCode(selected.code)"><Icon name="copy" :size="14" />复制</button>
        <button class="text-link" @click="resetCode">重置邀请码</button>
      </div>
    </div>
    <div v-if="tab !== 'discussion'" class="table-toolbar room-actions">
      <el-input v-if="tab === 'members'" v-model="memberSearch" placeholder="搜索成员编号或昵称"
        aria-label="搜索班级成员" clearable>
        <template #prefix><Icon name="search" :size="16" /></template>
      </el-input>
      <span v-else class="muted">共 {{ roomExams.length }} 场考试 · 北京时间</span>
      <div v-if="managing && !selected.archived" class="button-row">
        <el-button v-if="tab === 'members'" @click="importDialog = true"><Icon name="upload" :size="15" />导入成员</el-button>
        <el-button type="primary" @click="router.push('/exams/new?room=' + selected.id)">安排考试</el-button>
        <el-dropdown trigger="click">
          <button class="icon-btn" aria-label="班级操作"><Icon name="more" /></button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item @click="renameClass">修改名称</el-dropdown-item>
              <el-dropdown-item @click="archiveClass">归档班级</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </div>
    <DiscussionBoard v-if="tab === 'discussion'" :key="selected.id" :room="selected"
      :exams="roomExams" :read-key="readKey" />
    <div v-else-if="tab === 'members'" class="table-scroll">
      <table class="stacked-table">
        <thead>
          <tr>
            <th>成员</th>
            <th>用户编号</th>
            <th>加入时间</th>
            <th>状态</th>
            <th v-if="!selected.archived">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in members" :key="m.id">
            <td>
              <span class="person-cell"
                ><span class="avatar small">{{ m.name[0] }}</span
                >{{ m.name }}</span
              >
            </td>
            <td data-label="用户编号" class="mono">{{ m.id }}</td>
            <td data-label="加入时间">{{ formatTime(m.joined) }}</td>
            <td data-label="状态">
              <span class="status-label positive"
                ><Icon name="success" :size="14" />正常</span
              >
            </td>
            <td v-if="!selected.archived" data-label="操作">
              <button class="text-link remove-member" @click="remove(m.id)">
                移除
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <el-empty v-if="!members.length" :description="memberSearch ? '没有匹配的成员' : '暂无成员'" />
    </div>
    <div v-else-if="roomExams.length" class="room-exams">
      <RouterLink v-for="exam in roomExams" :key="exam.id" :to="'/exams/' + exam.id">
        <Icon name="calendar" />
        <b>{{ exam.title }}</b>
        <time :datetime="exam.start">{{ formatTime(exam.start) }} – {{ formatTime(exam.end) }}</time>
        <span class="tag" :class="exam.status === '进行中' ? 'green' : 'blue'">{{ exam.receipt && !exam.published ? '已交卷' : exam.status }}</span>
        <Icon name="right" :size="16" />
      </RouterLink>
    </div>
    <el-empty v-else description="暂无考试安排" />
  </section>
  <el-empty v-else-if="route.query.room" description="班级不存在或已退出">
    <RouterLink class="text-link" to="/classes">返回我的班级</RouterLink>
  </el-empty>
  <el-empty v-else :description="teacher ? '尚未创建班级' : '尚未加入班级'" /><el-dialog
    v-model="dialog"
    :title="teacher ? '创建班级' : '加入班级'"
    width="min(450px,94vw)"
    ><el-form label-position="top"
      ><el-form-item v-if="teacher" label="班级名称"
        ><el-input
          v-model="name"
          placeholder="请输入班级名称"
          maxlength="60" /></el-form-item
      ><el-form-item v-else label="邀请码"
        ><el-input
          v-model="invite"
          placeholder="输入教师提供的邀请码，如 SE2026" /></el-form-item></el-form
    ><template #footer
      ><el-button @click="dialog = false">取消</el-button
      ><el-button type="primary" @click="teacher ? create() : join()">{{
        teacher ? "创建班级" : "确认邀请码"
      }}</el-button></template
    ></el-dialog
  ><el-dialog v-model="importDialog" title="导入班级成员" width="540px"
    ><p>每行一个成员，格式为“用户编号,昵称”，重复用户自动跳过。</p>
    <el-input
      v-model="csv"
      type="textarea"
      :rows="7"
      placeholder="20230005,王同学&#10;20230006,赵同学"
    />
    <p v-for="e in importErrors" :key="e" class="danger tiny">{{ e }}</p>
    <template #footer
      ><el-button @click="importDialog = false">取消</el-button
      ><el-button type="primary" @click="importMembers"
        >校验并导入</el-button
      ></template
    ></el-dialog
  >
</template>

<style scoped>
.class-heading.compact { margin-bottom: 10px; }
.room-header { min-width: 0; }
.room-title, .room-summary, .room-summary span, .switch-room, .section-nav, .class-sections button {
  display: flex; align-items: center; gap: 7px;
}
.room-title, .room-summary { flex-wrap: wrap; }
.room-title { gap: 8px 12px; }
.room-title h1 { font-size: clamp(22px, 2vw, 29px); }
.room-summary { margin-top: 12px; gap: 8px 22px; font-size: 14px; color: var(--secondary); }
.room-summary span { min-width: 0; overflow-wrap: anywhere; }
.room-summary svg { color: #607cd0; flex: none; }
.switch-room { color: var(--blue); background: white; border: 1px solid #dae3ff; padding: 6px 10px; border-radius: 8px; font-size: 13px; }
.switch-room:hover { border-color: #91aafd; }
.room-option { max-width: min(70vw, 360px); white-space: normal; overflow-wrap: anywhere; }
.room-option.current { color: var(--blue); font-weight: 600; }
.section-nav { justify-content: space-between; border-bottom: 1px solid var(--line); gap: 10px; }
.section-nav .class-sections { margin: 0; border: 0; flex-wrap: nowrap; }
.class-sections button { min-height: 51px; }
.discussion-dot { width: 7px; height: 7px; background: var(--coral); border-radius: 50%; align-self: flex-start; margin-top: 3px; }
.join-room { height: 32px; font-size: 13px; padding-inline: 11px; margin-bottom: 5px; color: var(--secondary); }
.class-details .room-actions { padding-block: 16px; justify-content: space-between; }
.room-actions .muted { font-size: 13px; }
.room-actions .el-input { width: 260px; }
.remove-member { color: var(--secondary); }
.remove-member:hover, .remove-member:focus-visible { color: var(--coral); }
.class-details .invite-strip {
  margin: 16px 0 0;
  color: #525185;
  border: none;
  background: #f5f4ff;
  border-radius: 12px;
  flex-wrap: wrap;
  gap: 10px 16px;
}
.invite-strip b { color: #594dc3; font: 600 18px ui-monospace, monospace; letter-spacing: 1px; }
.invite-strip > span, .invite-strip > div { display: flex; align-items: center; gap: 7px; }
.invite-strip > div { margin-left: auto; gap: 18px; }
.invite-strip .text-link { min-height: 30px; }
.invite-strip .text-link:last-child { color: var(--secondary); }
.room-exams time { font-size: 14px; }
.room-exams a {
  display: flex;
  align-items: center;
  gap: 12px 18px;
  flex-wrap: wrap;
  border-top: 1px solid var(--line);
  padding: 20px 0;
  color: var(--secondary);
  transition: color .2s;
}
.room-exams b { flex: 1; color: var(--ink); overflow-wrap: anywhere; font-size: 16px; }
.room-exams a:hover b { color: var(--blue); }
@media (max-width: 760px) {
  .class-heading.compact { margin-bottom: 4px; }
  .class-heading .room-header:first-child { padding-right: 0; }
  .room-title { padding-right: 74px; gap: 7px; }
  .room-title h1 { font-size: clamp(18px, 5vw, 20px); }
  .room-summary { font-size: 13px; gap: 8px 14px; }
  .room-summary span { gap: 5px; }
  .class-heading:deep(.heading-art) { width: 170px; top: -2px; bottom: auto; right: -28px; opacity: .8; }
  .join-room { padding-inline: 8px; }
  .class-details .stacked-table tbody tr { gap: 5px 12px; }
  .class-details .stacked-table td:first-child { order: -2; width: auto; flex: 1; overflow-wrap: anywhere; }
  .class-details .stacked-table td[data-label="操作"] { order: -1; width: auto; }
  .class-details .stacked-table td.mono { width: 100%; font-size: 12px; overflow-wrap: anywhere; }
  .class-details .room-actions .button-row { margin-left: auto; }
}
@media (max-width: 620px) {
  .section-nav .class-sections { gap: clamp(11px, 4vw, 20px); }
  .class-sections button { min-height: 46px; gap: 4px; }
  .class-sections:has(button:nth-child(3)) svg { display: none; }
  .class-details .room-actions { gap: 10px; }
  .class-details .invite-strip { display: grid; grid-template-columns: 1fr auto; padding: 11px 14px; gap: 4px 10px; }
  .invite-strip > div { flex-direction: column; grid-column: 2; grid-row: 1 / 3; gap: 1px; }
  .invite-strip > div button:last-child { margin-left: 0; }
  .room-actions .el-button { padding-inline: 10px; }
  .room-exams a { display: grid; grid-template-columns: 1fr auto auto; gap: 8px; }
  .room-exams a > svg:first-child { display: none; }
  .room-exams time { grid-column: 1 / -1; grid-row: 2; font-size: 13px; }
}
@media (max-width: 370px) {
  .class-heading:deep(.heading-art) { width: 132px; top: 5px; }
  .room-title { padding-right: 48px; }
  .class-sections button { font-size: 13px; }
  .join-room { padding-inline: 6px; font-size: 12px; }
}
</style>

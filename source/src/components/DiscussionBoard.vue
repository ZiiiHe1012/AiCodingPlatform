<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { MessageCircle, Pin } from "lucide-vue-next";
import type { ClassRoom, Exam } from "../types";
import { formatTime } from "../domain";
import { useListView } from "../listView";
import { request } from "../services/api";
import { boardLink, categories, discussionPath, useTimedResource, useDiscussionDraft, type Board, type Category } from "../services/discussions";
import ProfileAvatar from "./ProfileAvatar.vue";
import Icon from "./Icon.vue";
import LoadState from "./LoadState.vue";

const props = defineProps<{ room: ClassRoom; exams: Exam[]; readKey: string }>();
const route = useRoute(), router = useRouter();
const path = discussionPath(props.room.id);
const { data: board, error, load } = useTimedResource<Board>(path);
const problem = String(route.query.problem || ""), exam = String(route.query.exam || "");
const ready = computed(() => !!board.value);
const scope = router.resolve(boardLink(props.room.id, problem || undefined, exam || undefined)).fullPath;
const { view } = useListView("discussions", { category: "全部", search: "", page: 1 }, ready, scope);
const pageSize = 15;
const list = ref<HTMLElement>();
if (problem || exam) view.category = "全部";
async function changePage(page: number) {
  view.page = page;
  await nextTick();
  list.value?.scrollIntoView({ block: "start" });
  list.value?.querySelector<HTMLElement>(".topic")?.focus({ preventScroll: true });
}
const choices = computed(() => board.value?.problems || []);
const titles = computed(() => new Map(choices.value.map(p => [p.id, p.title])));
const problemName = (id: string) => titles.value.get(id);
const examName = (id: string) => props.exams.find(e => e.id === id)?.title;
function preview(text: string) {
  return text.split(/^`{3,}|^~{3,}/m, 1)[0].replace(/^[#>]+\s*|\*\*|`/gm, "").trim() || "查看代码片段";
}
const filtered = computed(() => {
  const keyword = view.search.trim().toLowerCase();
  if (board.value?.restricted) return board.value.items;
  return (board.value?.items || []).filter(t => {
    if ((problem && t.problemId !== problem) || (exam && t.examId !== exam)) return false;
    if (view.category !== "全部" && view.category !== t.category) return false;
    return !keyword || [t.title, t.preview, t.author, t.problemId, t.examId && examName(t.examId),
      t.problemId && problemName(t.problemId)].some(text => text?.toLowerCase().includes(keyword));
  });
});
watch(() => [view.category, view.search], () => { view.page = 1; });
watch(filtered, items => { view.page = Math.min(view.page, Math.max(1, Math.ceil(items.length / pageSize))); });
watch(board, data => {
  if (!data) return;
  if (data.restricted || data.archived) composing.value = false;
  if (!document.hidden && !data.restricted && !problem && !exam) {
    try { localStorage.setItem(props.readKey, data.serverTime); } catch { /* Storage disabled. */ }
  }
});

const composing = ref(false), saving = ref(false);
const draft = reactive({
  title: "", content: "", category: (exam ? "考试复盘" : "题目答疑") as Category,
  problemId: problem, examId: exam,
});
const notice = computed(() => draft.category === "考试通知");
const related = computed(() => notice.value || draft.category === "考试复盘");
const examChoices = computed(() => props.exams.filter(e => !e.personal &&
  (notice.value ? e.canManage && ["已发布", "进行中"].includes(e.status) : e.published)));
const projectChoices = computed(() => {
  if (!related.value) return choices.value;
  const paper = examChoices.value.find(e => e.id === draft.examId);
  return (paper?.problemIds || []).map(id => ({ id, title: problemName(id) || "" }));
});
function compose() {
  if (!draft.title && !draft.content) {
    draft.category = exam ? "考试复盘" : problem ? "题目答疑" :
      categories.find(kind => kind === view.category) || "题目答疑";
    if (!problem && !exam) changeCategory();
  }
  composing.value = true;
}
useDiscussionDraft(() => composing.value && !!(draft.title.trim() || draft.content.trim()));
function changeCategory() {
  draft.examId = "";
  draft.problemId = "";
}
async function publish() {
  if (saving.value || !draft.title.trim() || !draft.content.trim() || (related.value && !draft.examId)) return;
  saving.value = true;
  try {
    const result = await request<{ id: string }>("POST", path, {
      title: draft.title, content: draft.content, category: draft.category,
      problemId: notice.value ? undefined : draft.problemId || undefined,
      examId: related.value ? draft.examId : undefined,
    });
    composing.value = false;
    ElMessage.success("发布成功");
    await router.push({ path: path + "/" + result.id, query: { problem: problem || undefined, exam: exam || undefined } });
  } catch (e) {
    ElMessage.error((e as Error).message);
    void load();
  } finally { saving.value = false; }
}
</script>

<template>
  <LoadState v-if="!board" :error="error" @retry="load" />
  <section v-else ref="list" class="discussions" aria-label="班级讨论">
    <p v-if="board.restricted" class="notice" role="status">考试进行中，仅显示本场教师通知。提前交卷后仍需等待考试结束。</p>
    <template v-else>
      <div v-if="problem || exam" class="focus-row">
        <strong><Icon :name="exam ? 'calendar' : 'book'" :size="17" />{{ examName(exam) }} {{ problem }} {{ problemName(problem) }}</strong>
        <RouterLink class="text-link" :to="boardLink(room.id)">查看全部讨论<Icon name="close" :size="14" /></RouterLink>
      </div>
      <div class="table-toolbar discussion-tools">
        <el-dropdown v-if="!exam && !problem" trigger="click" @command="view.category = $event">
          <button class="category-filter" :class="{ picked: view.category !== '全部' }">
            {{ view.category === '全部' ? '全部讨论' : view.category }}<Icon name="down" :size="15" />
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="kind in ['全部', ...categories]" :key="kind" :command="kind">
                {{ kind }}<Icon v-if="kind === view.category" name="success" :size="14" />
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-input v-model="view.search" placeholder="搜索" clearable aria-label="搜索班级讨论">
          <template #prefix><Icon name="search" :size="16" /></template>
        </el-input>
        <span v-if="board.archived" class="muted">班级已归档，仅可阅读</span>
        <span v-else-if="!board.manager && view.category === '考试通知'" class="muted">仅教师可发布通知</span>
        <el-button v-else type="primary" @click="compose">
          <Icon name="edit" :size="16" />发布讨论
        </el-button>
      </div>
    </template>

    <RouterLink v-for="t in filtered.slice((view.page - 1) * pageSize, view.page * pageSize)" :key="t.id"
      class="topic" :class="{ pinned: t.pinned }" :to="{ path: path + '/' + t.id, query: { problem: problem || undefined, exam: exam || undefined } }">
      <ProfileAvatar :name="t.author" :avatar="t.teacher ? 'violet' : 'blue'" :size="40" />
      <div class="topic-body">
        <h3 :title="t.title"><span v-if="t.pinned" class="pin"><Pin :size="13" />置顶</span>{{ t.title }}</h3>
        <p>{{ preview(t.preview) }}</p>
        <div class="byline">
          <span v-if="t.acceptedId" class="solved"><Icon name="success" :size="14" />已解决</span>
          <span v-if="t.closed"><Icon name="lock" :size="13" />已关闭</span>
          <b :class="{ staff: t.teacher }">{{ t.author }}<Icon v-if="t.teacher" name="shield" :size="15" aria-label="教师发布" /></b>
          <time :datetime="t.created">{{ formatTime(t.created) }}</time>
          <span v-if="!exam && view.category === '全部'" class="category">{{ t.category }}</span>
          <span v-if="t.problemId && !problem" class="project" :title="problemName(t.problemId)">
            <Icon name="book" :size="14" />{{ t.problemId }} {{ problemName(t.problemId) }}
          </span>
          <span v-if="t.examId && !exam && !t.problemId" class="project"><Icon name="calendar" :size="14" />{{ examName(t.examId) }}</span>
        </div>
      </div>
      <span v-if="t.category !== '考试通知'" class="replies" :aria-label="t.replyCount + '条回复'"><MessageCircle :size="16" />{{ t.replyCount }}<span>条回复</span></span>
      <Icon v-else name="right" :size="16" />
    </RouterLink>
    <el-empty v-if="!filtered.length" :image-size="128"
      :description="board.restricted ? '暂无考试通知' : view.search || view.category !== '全部' ? '没有匹配的讨论' :
        board.archived ? '暂无讨论' : '还没有讨论，分享你的第一个问题吧'">
      <button v-if="!board.restricted && (view.search || view.category !== '全部')" class="text-link"
        @click="view.search = ''; view.category = '全部'">清除筛选</button>
    </el-empty>
    <el-pagination v-if="filtered.length > pageSize" :current-page="view.page" :total="filtered.length"
      :page-size="pageSize" :pager-count="5" layout="prev, pager, next" @update:current-page="changePage" />

    <el-dialog v-model="composing" title="发布讨论" width="min(660px, 94vw)" align-center :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="publish">
        <div class="destination"><Icon name="users" :size="16" />{{ room.name }}</div>
        <el-form-item label="标题">
          <el-input v-model="draft.title" maxlength="80" show-word-limit placeholder="一句话说清你的问题或想法" />
        </el-form-item>
        <div v-if="exam || problem" class="recap-context">
          <b>{{ exam ? '考试复盘' : '题目答疑' }}</b><template v-if="exam"> · {{ examName(exam) }}</template>
          <div v-if="problem">{{ problem }} {{ problemName(problem) }}</div>
        </div>
        <div v-else class="compose-row">
          <el-form-item label="分类">
            <el-select v-model="draft.category" aria-label="讨论分类" @change="changeCategory">
              <el-option v-for="kind in categories.filter(k => board?.manager || k !== '考试通知')"
                :key="kind" :value="kind" :label="kind" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="related" label="关联考试">
            <el-select v-model="draft.examId" aria-label="关联考试" placeholder="选择考试"
              :no-data-text="notice ? '暂无已发布且未结束的考试' : '成绩发布后可复盘'" @change="draft.problemId = ''">
              <el-option v-for="e in examChoices" :key="e.id" :label="e.title" :value="e.id" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="!notice" label="关联题目（选填）">
            <el-select v-model="draft.problemId" aria-label="关联题目" placeholder="搜索题号或题名"
              filterable clearable :disabled="related && !draft.examId">
              <el-option v-for="p in projectChoices" :key="p.id" :label="p.id + ' ' + p.title" :value="p.id" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="正文">
          <el-input v-model="draft.content" type="textarea" :rows="6" maxlength="10000" show-word-limit
            placeholder="支持 Markdown，使用三反引号包裹代码块" />
        </el-form-item>
        <p class="muted tiny">{{ notice ? '仅本场考生和管理教师可见，通知不开放回复。' :
          related ? '仅本场考生和管理教师可见，请勿公开成绩或他人的作答。' : '本班可见，请勿发布个人信息或考试答案。' }}</p>
      </el-form>
      <template #footer>
        <el-button @click="composing = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!draft.title.trim() || !draft.content.trim() ||
          (related && !draft.examId)" @click="publish">发布</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.discussions { min-width: 0; animation: page-enter .2s var(--ease-out); }
.focus-row, .focus-row strong, .category-filter, .byline, .replies, .destination { display: flex; align-items: center; gap: 7px; }
.focus-row, .recap-context {
  margin-top: 16px; padding: 12px 16px; border-radius: 12px;
  color: #294b99; background: #f1f6ff; overflow-wrap: anywhere;
}
.focus-row { flex-wrap: wrap; justify-content: space-between; }
.focus-row strong { font-size: 14px; min-width: 0; }
.focus-row svg, .destination svg { flex: none; }
.focus-row a { font-size: 13px; }
.discussions .discussion-tools { justify-content: flex-start; padding-block: 17px; gap: 12px; }
.discussion-tools .el-input { width: min(22vw, 255px); margin-left: auto; }
.discussion-tools .el-button { min-height: 38px; }
.discussion-tools .muted { font-size: 13px; }
.category-filter {
  min-height: 38px; padding: 0; border: 0; background: transparent;
  color: var(--ink); font-size: 16px; font-weight: 600; transition: color .18s;
}
.category-filter:hover, .category-filter.picked { color: var(--blue); }
.topic {
  display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center;
  gap: 16px; padding: 18px 14px; color: var(--secondary); border-bottom: 1px solid var(--line);
  transition: background .18s;
}
.topic.pinned { background: linear-gradient(110deg,#f3f6ff,#f9fbff); border-radius: 14px; border-color: transparent; }
.pinned + .pinned { margin-top: 6px; }
.topic:hover, .topic:focus-visible { background: #f5f8ff; }
.topic:is(:hover,:focus-visible) :is(h3,.replies) { color: var(--blue); }
.topic .personal-avatar { align-self: start; }
.topic h3 { margin: 0; color: var(--ink); font-size: 17px; line-height: 1.45; overflow-wrap: anywhere; transition: color .18s; }
.topic p { font-size: 14px; margin: 6px 0 9px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pin, .byline > :is(b,span) { display: inline-flex; align-items: center; gap: 4px; }
.pin { padding: 2px 7px; background: #e6eaff; font-size: 12px; color: #5348b8; border-radius: 6px; margin-right: 8px; vertical-align: 2px; }
.byline { color: var(--muted); font-size: 13px; gap: 5px 14px; flex-wrap: wrap; overflow-wrap: anywhere; }
.byline b { color: var(--secondary); font-weight: 500; }
.byline .staff { color: #604fba; font-weight: 600; }
.byline .solved { color: #037664; font-weight: 600; }
.byline .category::before { content: ""; width: 4px; height: 4px; border-radius: 50%; margin-right: 3px; background: #a1b4d5; }
.byline .project { color: #4766a3; min-width: 0; }
.byline svg { flex: none; }
.replies { color: var(--secondary); font-size: 14px; font-variant-numeric: tabular-nums; gap: 5px; }
.el-pagination { justify-content: center; margin-top: 24px; }
.destination { color: var(--secondary); font-size: 13px; margin-bottom: 16px; overflow-wrap: anywhere; }
.recap-context { line-height: 1.7; margin: 0 0 16px; }
.compose-row { display: flex; flex-wrap: wrap; gap: 0 14px; }
.compose-row .el-form-item { flex: 1 1 168px; min-width: 0; }
.compose-row .el-form-item:last-child { flex-grow: 2; }
@media (max-width: 1140px) {
  .discussion-tools .el-input { flex: 1; min-width: 0; }
}
@media (max-width: 620px) {
  .discussions .discussion-tools { gap: 9px; padding-block: 10px 14px; }
  .discussion-tools .el-button { padding-inline: 11px; }
  .category-filter { font-size: 14px; gap: 3px; }
  .topic { padding: 16px 0; grid-template-columns: minmax(0,1fr) auto; gap: 8px; }
  .topic.pinned { padding: 14px 11px; }
  .topic .personal-avatar, .replies span { display: none; }
  .topic h3 { font-size: 16px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .topic p { margin: 5px 0 8px; }
  .byline { gap: 4px 9px; font-size: 12px; }
  .byline .project { display: block; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .project svg { margin-right: 5px; vertical-align: -2px; }
  .replies { align-self: start; padding-top: 2px; }
  .compose-row { gap: 0 10px; }
  .compose-row .el-form-item { flex-basis: 118px; }
}
@media (max-width: 360px) {
  .discussion-tools .el-button svg { display: none; }
  .discussion-tools :deep(.el-input__wrapper) { padding-inline: 8px; }
}
</style>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { MessageCircle, Pin } from "lucide-vue-next";
import type { ClassRoom, Exam } from "../types";
import { formatTime } from "../domain";
import { useListView } from "../listView";
import { request } from "../services/api";
import { boardLink, categories, discussionPath, useDiscussion, type Board, type Category } from "../services/discussions";
import ProfileAvatar from "./ProfileAvatar.vue";
import Icon from "./Icon.vue";
import LoadState from "./LoadState.vue";

const props = defineProps<{ room: ClassRoom; exams: Exam[]; readKey: string }>();
const route = useRoute(), router = useRouter();
const path = discussionPath(props.room.id);
const { data: board, error, load } = useDiscussion<Board>(path);
const problem = String(route.query.problem || ""), exam = String(route.query.exam || "");
const ready = computed(() => !!board.value);
const { view } = useListView("discussions", { category: "全部", search: "", page: 1 }, ready, route.fullPath);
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
watch(filtered, items => { view.page = Math.min(view.page, Math.max(1, Math.ceil(items.length / 15))); });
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
function changeCategory() {
  draft.examId = related.value && !notice.value ? exam : "";
  draft.problemId = projectChoices.value.some(p => p.id === problem) ? problem : "";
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
  <section v-else class="discussions" aria-label="班级讨论">
    <p v-if="board.restricted" class="notice" role="status">考试进行中，仅显示本场教师通知。提前交卷后仍需等待考试结束。</p>
    <template v-else>
      <div v-if="problem || exam" class="focus-row">
        <strong>{{ examName(exam) }} {{ problem }} {{ problemName(problem) }}</strong>
        <RouterLink class="text-link" :to="boardLink(room.id)">查看全部讨论<Icon name="close" :size="14" /></RouterLink>
      </div>
      <div class="table-toolbar discussion-tools">
        <div class="categories">
          <button v-for="kind in ['全部', ...categories]" :key="kind" :aria-pressed="view.category === kind"
            @click="view.category = kind">{{ kind }}</button>
        </div>
        <el-input v-model="view.search" placeholder="标题、题目或作者" clearable aria-label="搜索班级讨论">
          <template #prefix><Icon name="search" :size="16" /></template>
        </el-input>
        <el-button v-if="!board.archived" type="primary" @click="composing = true">
          <Icon name="plus" :size="16" />发布讨论
        </el-button>
        <span v-else class="muted">班级已归档，仅可阅读</span>
      </div>
    </template>

    <RouterLink v-for="t in filtered.slice((view.page - 1) * 15, view.page * 15)" :key="t.id"
      class="topic" :to="{ path: path + '/' + t.id, query: { problem: problem || undefined, exam: exam || undefined } }">
      <ProfileAvatar :name="t.author" :avatar="t.teacher ? 'violet' : 'blue'" :size="40" />
      <div class="topic-body">
        <div class="inline-tags">
          <span v-if="t.pinned" class="pin"><Pin :size="14" />置顶</span>
          <h3>{{ t.title }}</h3>
          <span v-if="t.acceptedId" class="tag green"><Icon name="success" :size="13" />已解决</span>
          <span v-if="t.closed" class="tag gray">已关闭</span>
        </div>
        <p>{{ preview(t.preview) }}</p>
        <div class="byline">
          <b>{{ t.author }}</b><span v-if="t.teacher" class="staff"><Icon name="shield" :size="14" />教师发布</span>
          <time>{{ formatTime(t.created) }}</time><span>{{ t.category }}</span>
          <span v-if="t.problemId" class="project">{{ t.problemId }} {{ problemName(t.problemId) }}</span>
          <span v-if="t.examId">{{ examName(t.examId) }}</span>
        </div>
      </div>
      <span v-if="t.category !== '考试通知'" class="replies"><MessageCircle :size="16" />{{ t.replyCount }}<span>条回复</span></span>
      <Icon v-else name="right" :size="16" />
    </RouterLink>
    <el-empty v-if="!filtered.length" :image-size="128"
      :description="board.restricted ? '暂无考试通知' : view.search || view.category !== '全部' ? '没有匹配的讨论' :
        board.archived ? '暂无讨论' : '还没有讨论，分享你的第一个问题吧'">
      <button v-if="!board.restricted && (view.search || view.category !== '全部')" class="text-link"
        @click="view.search = ''; view.category = '全部'">清除筛选</button>
    </el-empty>
    <el-pagination v-if="filtered.length > 15" v-model:current-page="view.page" :total="filtered.length"
      :page-size="15" layout="prev, pager, next" />

    <el-dialog v-model="composing" title="发布讨论" width="min(620px, 94vw)" :close-on-click-modal="false">
      <el-form label-position="top" @submit.prevent="publish">
        <el-form-item label="标题">
          <el-input v-model="draft.title" maxlength="80" show-word-limit placeholder="一句话说清你的问题或想法" />
        </el-form-item>
        <div class="compose-row">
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
          <el-input v-model="draft.content" type="textarea" :rows="7" maxlength="10000" show-word-limit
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
.focus-row, .categories, .byline, .replies, .pin { display: flex; align-items: center; gap: 6px; }
.focus-row { flex-wrap: wrap; justify-content: space-between; padding-block: 4px 12px; color: var(--blue); }
.focus-row strong { overflow-wrap: anywhere; font-size: 15px; }
.discussion-tools { justify-content: flex-start; }
.discussion-tools .el-input { width: min(23vw, 250px); margin-left: auto; }
.categories { gap: 3px; flex-wrap: wrap; }
.categories button { padding: 8px 11px; border: none; background: transparent; border-radius: 9px; color: var(--secondary); font-size: 14px; transition: background .18s, color .18s; }
.categories button:hover { background: #f6f8fd; }
.categories button[aria-pressed=true] { background: #edf3ff; color: var(--blue); font-weight: 600; }
.topic { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 15px; padding: 20px 8px; color: var(--secondary); border-top: 1px solid var(--line); transition: background .18s; }
.topic:hover, .topic:focus-visible { background: #f8faff; }
.topic:hover h3 { color: var(--blue); }
.topic .personal-avatar { align-self: start; }
.topic h3 { margin: 0; color: var(--ink); font-size: 17px; line-height: 1.45; overflow-wrap: anywhere; transition: color .18s; }
.topic p { font-size: 14px; margin: 7px 0 10px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.byline { color: var(--muted); font-size: 13px; gap: 5px 13px; flex-wrap: wrap; overflow-wrap: anywhere; }
.byline b { color: var(--secondary); font-weight: 500; }
.project { color: #4769b7; }
.staff, .pin { display: inline-flex; align-items: center; gap: 4px; color: #684fc6; font-weight: 600; font-size: 13px; }
.replies { font-size: 14px; gap: 5px; }
.el-pagination { justify-content: center; margin-top: 24px; }
.compose-row { display: flex; flex-wrap: wrap; gap: 0 14px; }
.compose-row .el-form-item { flex: 1 1 155px; min-width: 0; }
.compose-row .el-form-item:last-child { flex-grow: 2; }
@media (max-width: 1150px) {
  .categories { width: 100%; }
  .discussion-tools .el-input { margin-left: 0; flex: 1; }
}
@media (max-width: 620px) {
  .categories { gap: 0; justify-content: space-between; }
  .categories button { padding: 9px 4px; font-size: clamp(12px, 3.4vw, 14px); }
  .topic { padding: 18px 0; grid-template-columns: minmax(0,1fr) auto; gap: 7px; }
  .topic .personal-avatar, .replies span { display: none; }
  .topic h3 { font-size: 16px; }
  .byline { gap: 4px 9px; font-size: 12px; }
  .replies { align-self: start; padding-top: 3px; }
}
</style>

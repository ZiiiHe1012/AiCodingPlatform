<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { MessageCircle, Pin, Reply as ReplyIcon } from "lucide-vue-next";
import ChatMarkdown from "../components/ChatMarkdown.vue";
import Icon from "../components/Icon.vue";
import LoadState from "../components/LoadState.vue";
import ProfileAvatar from "../components/ProfileAvatar.vue";
import { formatTime } from "../domain";
import { workspacePath } from "../workspaceWindow";
import { request } from "../services/api";
import { showError } from "../services/management";
import { boardLink, discussionPath, useTimedResource, useDiscussionDraft, type Discussion, type Reply } from "../services/discussions";

const route = useRoute(), router = useRouter();
const room = String(route.params.room);
const back = boardLink(room, String(route.query.problem || "") || undefined, String(route.query.exam || "") || undefined);
const path = discussionPath(room) + "/" + encodeURIComponent(String(route.params.id));
const { data: topic, load, error } = useTimedResource<Discussion>(path);
const busy = ref(false), text = ref(""), parent = ref<Reply>();
const editor = ref<HTMLTextAreaElement>();
const canReply = computed(() => topic.value && !topic.value.closed && !topic.value.restricted &&
  !topic.value.archived && topic.value.category !== "考试通知");
const replies = computed(() => new Map(topic.value?.replies.map(r => [r.id, r])));
watch(replies, list => {
  if (topic.value && parent.value && !list.has(parent.value.id)) {
    parent.value = undefined;
    ElMessage.info("原回复已删除，你输入的内容已保留");
  }
});
useDiscussionDraft(() => !!text.value.trim());
function respond(answer?: Reply) {
  parent.value = answer;
  editor.value?.focus({ preventScroll: true });
  editor.value?.form?.scrollIntoView({ block: "nearest" });
}
function jump(id: string) {
  const answer = document.getElementById(id);
  answer?.focus({ preventScroll: true });
  answer?.scrollIntoView({ block: "start" });
}
async function update(method: "POST" | "PATCH" | "DELETE", data?: object, replyId?: string) {
  if (busy.value) return;
  busy.value = true;
  const target = replyId ? path + "/replies/" + replyId : path;
  try {
    if (method === "DELETE") {
      await ElMessageBox.confirm(replyId ? "确认删除这条回复？" : "确认删除讨论及全部回复？",
        "删除后无法恢复", { confirmButtonText: "删除", type: "warning" });
    }
    if (method === "POST") {
      const result = await request<{ id: string }>("POST", path + "/replies", { content: text.value, parentId: parent.value?.id });
      text.value = "";
      parent.value = undefined;
      await load();
      await nextTick();
      jump(result.id);
    } else {
      await request(method, target, data);
      if (method === "DELETE" && !replyId) {
        text.value = "";
        await router.replace(back);
      } else await load();
    }
  } catch (e) {
    showError(e);
    if (e instanceof Error) await load();
  } finally { busy.value = false; }
}
</script>

<template>
  <div class="thread">
    <div class="thread-nav">
      <RouterLink class="text-link back" :to="back"><Icon name="back" :size="16" />返回班级讨论</RouterLink>
      <span v-if="topic" :title="topic.roomName">{{ topic.roomName }}</span>
    </div>
    <LoadState v-if="!topic" :error="error" @retry="load" />
    <template v-else>
      <article class="question">
        <div class="context">
          <span class="tag blue">{{ topic.category }}</span>
          <span v-if="topic.pinned" class="staff"><Pin :size="14" />置顶</span>
          <span v-if="topic.closed" class="tag gray">已关闭</span>
          <button v-if="topic.acceptedId" class="tag green" @click="jump(topic.acceptedId)">
            <Icon name="success" :size="15" />查看已采纳回复<Icon name="down" :size="14" />
          </button>
          <el-dropdown v-if="topic.manager && !topic.archived" trigger="click" class="manage">
            <button class="icon-btn" aria-label="管理讨论"><Icon name="more" /></button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item @click="update('PATCH', { pinned: !topic.pinned })">{{ topic.pinned ? '取消置顶' : '置顶讨论' }}</el-dropdown-item>
                <el-dropdown-item v-if="topic.category !== '考试通知'" @click="update('PATCH', { closed: !topic.closed })">
                  {{ topic.closed ? '重新开放' : '关闭讨论' }}
                </el-dropdown-item>
                <el-dropdown-item divided @click="update('DELETE')"><span class="danger">删除讨论</span></el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
        <h1>{{ topic.title }}</h1>
        <div class="byline">
          <ProfileAvatar :name="topic.author" :avatar="topic.teacher ? 'violet' : 'blue'" :size="34" />
          <strong>{{ topic.author }}</strong><span v-if="topic.teacher" class="staff"><Icon name="shield" :size="14" />教师发布</span>
          <time>{{ formatTime(topic.created) }}</time>
        </div>
        <div v-if="topic.problemId || topic.examId" class="links">
          <RouterLink v-if="topic.examId" class="text-link" :to="'/exams/' + topic.examId">
            <Icon name="calendar" :size="15" />{{ topic.examTitle }}
          </RouterLink>
          <a v-if="topic.problemId && (topic.problemTitle || (topic.examId && !topic.manager))"
            class="text-link" :href="workspacePath(topic.problemId, topic.manager ? undefined : topic.examId || undefined)"
            target="_blank" rel="noopener">
            <Icon name="book" :size="15" />{{ topic.problemId }} {{ topic.problemTitle }}<Icon name="external" :size="14" />
          </a>
          <span v-else-if="topic.problemId">{{ topic.problemId }}</span>
        </div>
        <ChatMarkdown :content="topic.content" interactive-code />
      </article>
      <p v-if="topic.archived" class="notice">班级已归档，讨论仅可阅读。</p>
      <template v-if="topic.category !== '考试通知'">
        <div class="thread-heading">
          <h2><MessageCircle :size="19" />{{ topic.replies.length }} 条回复</h2>
          <el-button v-if="canReply" type="primary" plain @click="respond()"><Icon name="edit" :size="15" />写回复</el-button>
          <span v-else-if="topic.closed" class="muted">讨论已关闭</span>
        </div>
        <article v-for="answer in topic.replies" :id="answer.id" :key="answer.id" tabindex="-1"
          class="answer" :class="{ accepted: topic.acceptedId === answer.id }">
          <div class="byline">
            <ProfileAvatar :name="answer.author" :size="32" :avatar="answer.teacher ? 'violet' : 'blue'" />
            <strong>{{ answer.author }}</strong>
            <span v-if="answer.teacher" class="staff">教师解答</span>
            <span v-if="answer.endorsed" class="tag blue">教师推荐</span>
            <span v-if="topic.acceptedId === answer.id" class="tag green"><Icon name="success" :size="14" />已采纳</span>
            <time>{{ formatTime(answer.created) }}</time>
          </div>
          <button v-if="answer.parentId" class="text-link parent" @click="jump(answer.parentId)">
            <ReplyIcon :size="14" />回复 {{ replies.get(answer.parentId)?.author }}
          </button>
          <ChatMarkdown :content="answer.content" interactive-code />
          <div v-if="canReply || (topic.manager && !topic.archived)" class="actions">
            <button v-if="canReply" class="text-link" @click="respond(answer)"><ReplyIcon :size="15" />回复</button>
            <button v-if="canReply && topic.mine && !answer.mine" class="text-link"
              @click="update('PATCH', { accepted: topic.acceptedId !== answer.id }, answer.id)">
              {{ topic.acceptedId === answer.id ? '取消采纳' : '采纳回复' }}
            </button>
            <button v-if="canReply && topic.manager && !answer.teacher" class="text-link"
              @click="update('PATCH', { endorsed: !answer.endorsed }, answer.id)">{{ answer.endorsed ? '取消推荐' : '推荐回复' }}</button>
            <button v-if="topic.manager && !topic.archived" class="text-link remove"
              @click="update('DELETE', undefined, answer.id)">删除回复</button>
          </div>
        </article>
        <form v-if="canReply" class="respond" @submit.prevent="update('POST')">
          <div v-if="parent" class="target">
            回复 {{ parent.author }} <button type="button" class="text-link" @click="respond()">取消指定回复</button>
          </div>
          <textarea ref="editor" v-model="text" aria-label="回复内容" :rows="4" maxlength="10000" :readonly="busy"
            placeholder="分享你的思路或补充一个例子…" @keydown.ctrl.enter.prevent="text.trim() && update('POST')"
            @keydown.meta.enter.prevent="text.trim() && update('POST')" />
          <div class="send">
            <span>支持 Markdown 和代码块</span>
            <el-button type="primary" native-type="submit" :disabled="!text.trim()" :loading="busy">
              <Icon name="send" :size="15" />发布回复
            </el-button>
          </div>
        </form>
      </template>
    </template>
  </div>
</template>

<style scoped>
.thread { max-width: 900px; margin: 0 auto; padding-bottom: 28px; overflow-wrap: anywhere; }
.thread-nav { display: flex; align-items: center; gap: 14px; margin-bottom: 22px; }
.thread-nav .back { flex: none; padding: 8px 12px; background: #f1f5ff; border-radius: 9px; }
.thread-nav .back:hover { background: #e6eeff; text-decoration: none; }
.thread-nav span { color: var(--secondary); font-size: 14px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.context, .byline, .thread-heading, .links, .actions, .target, .send {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 14px; color: var(--secondary);
}
.context { font-weight: 500; }
.context button.tag { border: 0; min-height: 30px; padding: 4px 9px; border-radius: 8px; font-size: 13px; }
.context .tag.blue { font-size: 13px; }
.context button.tag:hover { background: #d5f4eb; }
.manage, time { margin-left: auto; }
.thread h1 { font-size: clamp(22px, 2.3vw, 30px); line-height: 1.4; margin: 12px 0 18px; }
.byline strong { color: var(--ink); font-size: 15px; }
.byline time { font-size: 13px; color: var(--muted); }
.staff { color: #6951bb; display: inline-flex; gap: 4px; align-items: center; font-size: 13px; font-weight: 600; }
.links { gap: 10px 22px; padding: 12px 16px; margin-top: 18px; background: #f3f7ff; border-radius: 12px; }
.links a { max-width: 100%; min-height: 24px; }
.links :deep(svg) { flex: none; }
.thread .chat-markdown { margin: 16px 0; font-size: 15px; }
.question .chat-markdown { font-size: 16px; }
.thread-heading, .send, .target { justify-content: space-between; }
.thread-heading { margin-top: 24px; padding: 12px 0; border-bottom: 1px solid var(--line); }
.thread-heading .el-button { gap: 6px; border-color: transparent; }
.thread-heading h2 { display: inline-flex; align-items: center; gap: 8px; font-size: 17px; }
.answer { padding: 20px 0 14px; border-bottom: 1px solid var(--line); scroll-margin-top: 20px; }
.answer.accepted { background: linear-gradient(110deg,#eafaf5,#f7fcfb); padding: 18px 22px 12px; border-radius: 15px; border: 0; margin-top: 16px; }
.accepted .tag.green { background: #d3f4e9; font-weight: 600; }
.answer:focus { outline: 2px solid #89acfa; outline-offset: 3px; }
.actions { gap: 20px; }
.actions button, .parent { font-size: 13px; min-height: 34px; }
.actions .remove { margin-left: auto; color: var(--muted); }
.actions .remove:hover { color: var(--coral); }
.parent { margin-top: 12px; }
.respond {
  margin-top: 22px; padding: 0 16px 12px; border: 1px solid #dce5f2; border-radius: 14px;
  background: #f9fbff; transition: border-color .16s, box-shadow .16s, background .16s;
}
.respond:focus-within { background: white; border-color: #93b3ff; box-shadow: var(--focus-ring); }
.respond .target { padding: 12px 0; border-bottom: 1px solid var(--line); }
.respond textarea {
  width: 100%; border: none; outline: none; display: block; padding: 14px 0; resize: vertical;
  background: transparent; color: var(--ink); font: inherit; line-height: 1.7;
}
.send { padding-top: 10px; font-size: 13px; border-top: 1px solid var(--line); }
@media(max-width: 620px) {
  .thread-nav { gap: 9px; margin-bottom: 16px; }
  .thread-nav span { font-size: 13px; }
  .links { padding: 10px 12px; }
  .respond { padding-inline: 10px; }
  .respond .el-button { padding-inline: 10px; }
  .answer.accepted { padding: 15px; }
  .byline, .context { gap: 6px; }
  .actions { gap: 13px; }
  .actions button { min-height: 38px; }
  .send { font-size: 12px; }
}
</style>

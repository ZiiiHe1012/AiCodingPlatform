<script setup lang="ts">
import LoadState from "../components/LoadState.vue";
import PageHeading from "../components/PageHeading.vue";
import { ref, computed, watch, onMounted } from "vue";
import { ElMessageBox } from "element-plus";
import { state } from "../store";
import { formatTime } from "../domain";
import { request, ApiError } from "../services/api";
import { errorText, allPages, showError } from "../services/management";
import Icon from "../components/Icon.vue";

interface BoardEntry { anonymous_id:string; nickname?:string; score:number; functional_score:number; rank:number; mine:boolean }
interface Board { frozen:boolean; frozen_at?:string; entries:BoardEntry[]; pending:{anonymous_id:string; status:string; mine:boolean}[]; updated_at:string; rules_version:string }
const loadError = ref("");
const exams = computed(() => state.exams.filter(e => !e.personal));
const examId = ref(exams.value.find(e => e.published && e.leaderboard)?.id || exams.value[0]?.id || "");
const publicBoards = ref<{id:string; title:string}[]>([]);
const publicPrefix = "public:";
const viewingPublic = computed(() => examId.value.startsWith(publicPrefix));
const publicId = computed(() => viewingPublic.value ? examId.value.slice(publicPrefix.length) : "");
const nameOf = (entry: BoardEntry) => entry.nickname || "选手 " + entry.anonymous_id;
const fetching = ref(false);
const discovering = ref(true);
const discoveryError = ref("");
async function loadBoards() {
  discovering.value = true;
  discoveryError.value = "";
  try {
    publicBoards.value = await allPages<{id:string;title:string}>("/leaderboards/public");
    if (!exams.value.some(e => e.published && e.leaderboard) && publicBoards.value.length) {
      examId.value = publicPrefix + publicBoards.value[0].id;
    }
  } catch (e) { discoveryError.value = errorText(e); }
  finally { discovering.value = false; }
}
onMounted(loadBoards);
const mine = ref(false);
const board = ref<Board | null>(null);
const exam = computed(() => exams.value.find(e => e.id === examId.value));
const entries = computed(() => board.value?.entries || []);
const shown = computed(() => entries.value.filter(e => !mine.value || e.mine));
const pending = computed(() => board.value?.pending || []);
let sequence = 0;
async function refresh() {
  const id = examId.value;
  const serial = ++sequence;
  if (!id) return;
  loadError.value = "";
  fetching.value = true;
  try {
    const url = viewingPublic.value
      ? "/leaderboards/public/" + encodeURIComponent(publicId.value)
      : "/exams/" + encodeURIComponent(id) + "/leaderboard";
    const result = await request<Board>("GET", url);
    if (serial === sequence) board.value = result;
  } catch (e) {
    if (serial !== sequence) return;
    board.value = null;
    if (!(e instanceof ApiError && e.status === 403)) loadError.value = errorText(e);
  } finally {
    if (serial === sequence) fetching.value = false;
  }
}
const changing = ref(false);
async function changeFreeze() {
  if (!board.value || changing.value) return;
  const id = examId.value, freeze = !board.value.frozen;
  try {
    await ElMessageBox.confirm(freeze ? "保存当前榜单。后续复核与成绩调整将在解封后对榜单生效。" : "恢复展示最新的已公布成绩。",
      freeze ? "封存榜单" : "解除封榜");
    changing.value = true;
    await request("PUT","/exams/"+encodeURIComponent(id)+"/leaderboard/freeze",{frozen:freeze});
    if (id === examId.value) await refresh();
  } catch (e) { showError(e); }
  finally { changing.value = false; }
}
watch(examId, () => { board.value = null; mine.value = false; void refresh(); }, {immediate:true});
</script>
<template>
  <PageHeading scene="trophy">
    <div>
      <h1>排行榜</h1>
      <span v-if="!viewingPublic && exam?.className" class="rank-class">{{ exam.className }}</span>
    </div>
    <el-select v-if="exams.length || publicBoards.length" v-model="examId" style="width: 320px" aria-label="选择排行榜">
      <el-option-group v-if="exams.length" label="班级榜">
        <el-option v-for="e in exams" :key="e.id" :label="e.title" :value="e.id"/>
      </el-option-group>
      <el-option-group v-if="publicBoards.length" label="公开赛事榜">
        <el-option v-for="e in publicBoards" :key="e.id" :label="e.title+' · 公开匿名榜'" :value="publicPrefix+e.id"/>
      </el-option-group>
    </el-select>
  </PageHeading>
  <template v-if="board"
    ><div v-if="entries.length" class="podium">
      <section
        v-for="p in entries.slice(0, 3)"
        :key="p.anonymous_id"
        class="panel podium-card"
        :data-rank="p.rank"
      >
        <span class="podium-rank">{{ String(p.rank).padStart(2, "0") }}</span
        ><span class="avatar podium-avatar">{{ nameOf(p)[0] }}</span>
        <h3>{{ nameOf(p) }}</h3>
        <b>{{ p.score.toFixed(2) }}<small>分</small></b>
        <p>需求达成 {{ p.functional_score }} / 100</p>
      </section>
    </div>
    <section class="panel">
      <div class="panel-heading">
        <div>
          <h2>
            {{ viewingPublic ? "公开匿名排名" : "班级排行榜" }} <span class="count-badge">{{ entries.length }}</span>
          </h2>
          <p>{{ board.frozen ? "已封榜 · " + formatTime(board.frozen_at || board.updated_at) : "更新于 " + formatTime(board.updated_at) }} · 规则 v{{ board.rules_version }}</p>
        </div>
        <div class="button-row">
          <el-button v-if="!viewingPublic && exam?.participantIds" :loading="changing" @click="changeFreeze">{{ board.frozen ? "解封榜单" : "封存榜单" }}</el-button>
          <el-button @click="refresh"><Icon name="refresh" :size="15" />刷新</el-button><el-button :aria-pressed="mine" :plain="mine" :type="mine ? 'primary' : 'default'" @click="mine = !mine"
            ><Icon name="users" :size="15" />{{
              mine ? "显示全部" : "定位我的排名"
            }}</el-button
          >
        </div>
      </div>
      <table v-if="shown.length" class="stacked-table">
        <thead>
          <tr>
            <th>名次</th>
            <th>参赛者</th>
            <th>总分</th>
            <th>需求达成</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="r in shown"
            :key="r.anonymous_id"
            :class="{ 'my-rank': r.mine }"
          >
            <td data-label="名次">
              <span class="rank-number" :class="{ 'top-rank': r.rank < 4 }">{{
                String(r.rank).padStart(2, "0")
              }}</span>
            </td>
            <td>
              <span class="person-cell"
                ><span class="avatar small">{{ nameOf(r)[0] }}</span
                >{{ nameOf(r) }}<span v-if="r.mine" class="tag blue"
                  >我</span
                ></span
              >
            </td>
            <td data-label="总分" class="score-text">{{ r.score.toFixed(2) }}</td>
            <td data-label="需求达成">{{ r.functional_score.toFixed(2) }}</td>
            <td data-label="状态">
              <span class="status-label positive"
                ><Icon name="success" :size="14" />有效最终成绩</span
              >
            </td>
          </tr>
        </tbody>
      </table>
      <el-empty v-if="!shown.length" :description="mine ? '你尚无上榜成绩' : '暂无已发布的有效成绩'" /><div v-if="shown.length" class="table-footer">
        先比总分，再比需求达成分。两项都相同则并列，排队和模型响应时间不影响排名。
      </div>
    </section>
    <section v-if="pending.length" class="panel waiting-rank">
      <Icon name="clock" />
      <div>
        <h3>待评记录单列</h3>
        <p>
          {{ pending.length }}
          份记录等待评分或复核，完成并满足公布条件后才会计入有效名次。
        </p>
      </div>
      <span class="tag orange">{{ pending.length }} 人待处理</span>
    </section></template
  ><LoadState v-else-if="fetching || discovering || loadError || discoveryError"
    :error="loadError || discoveryError" @retry="loadError ? refresh() : loadBoards()" />
  <el-empty
    v-else
    :description="examId ? '本场榜单尚未开放' : '暂无可查看的榜单'"
  />
</template>

<style scoped>
.rank-class { display: block; margin-top: 6px; color: #865312; font-size: 14px; }
.podium {
  display: grid;
  grid-template-columns: repeat(auto-fit,minmax(28%,1fr));
  gap: 16px;
  margin-bottom: 24px;
}
.podium-card {
  --medal: #af6411;
  --tint: #fff2cd;
  text-align: center;
  padding: 20px 8px;
  overflow-wrap: anywhere;
  position: relative;
  background: linear-gradient(white, var(--tint) 175%);
}
.podium-card[data-rank="2"] { --medal: #4e6eb2; --tint: #eaf1ff; }
.podium-card[data-rank="3"] { --medal: #b85c3c; --tint: #ffe6df; }
.podium-avatar { display: inline-flex; width: 54px; height: 54px; background: var(--tint); color: var(--medal); font-size: 21px; }
.podium-rank { position: absolute; top: 12px; left: 14px; color: var(--medal); font-size: 20px; font-weight: 700; }
.podium-card h3 { margin: 12px 0 6px; color: var(--ink); font-size: 15px; }
.podium-card b { color: var(--medal); font-size: 28px; font-variant-numeric: tabular-nums; }
.podium-card small { font-size: 13px; margin-left: 4px; }
.podium-card p { margin: 5px 0 0; color: var(--secondary); font-size: 13px; }
.waiting-rank { color: var(--secondary); background: #fffbf2; padding: 16px; flex-wrap: wrap; }
.waiting-rank h3 { color: var(--ink); }
@media (max-width: 760px) {
  .podium { gap: 6px; }
  .podium-card { padding: 5px 4px 16px; }
  .podium-rank { display: block; position: static; margin-bottom: 6px; font-size: 16px; }
  .podium-avatar { width: 40px; height: 40px; font-size: 16px; }
  .podium-card h3 { font-size: 13px; }
  .podium-card b { font-size: 18px; }
  .podium-card small, .podium-card p { font-size: 11px; }
}
</style>

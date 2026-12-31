<script setup lang="ts">
import ApiExample from "../components/ApiExample.vue";
import Icon from "../components/Icon.vue";
import PageHeading from "../components/PageHeading.vue";
import { apiRoot, endpoints } from "./apiEndpoints";

const setup = `API_URL="${apiRoot}"
read -rsp "API Key: " API_KEY; echo`;
const auth = '-H "Authorization: Bearer $API_KEY"';
const get = (path: string) => `curl -sS "$API_URL${path}" \\\n  ${auth}`;
const receipt = { submission_id: "SUB-123", status: "QUEUED" };
const body = {
  problem_version_id: "E1001@v2.0",
  files: { "src/tickets.ts": "// 替换为实际代码，并补齐其他工程文件" },
  explanation: "请填写改动原因与测试结果",
};

type Guide = {
  fields: [string, string][];
  request: string;
  result: string;
  data: object;
};

const guides: Record<typeof endpoints[number]["id"], Guide> = {
  problems: {
    fields: [
      ["view", "建议传 summary，省略工程文件。默认返回含 files 的题目。"],
      ["page / page_size", "页码从 1 开始，默认每页 20 条，可设为 1–100。"],
      ["q", "按编号、标题、标签或描述搜索。可搭配 bank、tag、type、difficulty、stack 筛选。"],
      ["completion_status", "可选未开始、进行中、已完成。也可用 solved=true 或 false 筛选。"],
    ],
    request: get("/problems?view=summary&page=1&page_size=1"),
    result: "从 data.items 选题。用 id 读取详情，保留 problem_version_id 供提交时使用。",
    data: { items: [{ id: "E1001", version: "v2.0", problem_version_id: "E1001@v2.0" }],
      total: 36, page: 1, page_size: 1 },
  },
  problem: {
    fields: [
      ["id", "必填。路径中只放题目编号，例如 E1001。"],
      ["version", "可选。传列表中的 version 固定版本，省略时获取最新可见的已发布版本。"],
    ],
    request: get("/problems/E1001?version=v2.0"),
    result: "查看 requirements 和 acceptance，按 entryFile 找到入口。保留 files 中的目录结构和其他文件，在此基础上修改代码。",
    data: { problem_version_id: "E1001@v2.0", entryFile: "src/tickets.ts", files: { "src/tickets.ts": "…" } },
  },
  submit: {
    fields: [
      ["Idempotency-Key", "必填请求头，最多 180 个字符。同一账户每次新提交用新键。超时重试时保持键和请求体不变，服务会返回原提交。"],
      ["problem_version_id", "必填字符串，直接使用题目详情返回的版本编号。只支持个人练习，请勿传入 exam_id。"],
      ["files", "必填对象，键为相对路径，值为文件文本。用 / 分隔目录，路径最长 240 个字符，不能含 .. 路径段或出现大小写冲突。共 1–100 个文件，UTF-8 内容合计最多 5 MiB。"],
      ["explanation", "说明文本，最多 50000 个字符。若 requiresHumanReview 为 true，须用三个独占一行的标题「## 独立诊断」「## 方案取舍」「## 验证证据」，每节正文至少 12 个非空白字符。"],
      ["ai_history", "可选对话数组，最多 500 条。每条含 role（user 或 assistant）和 text（最多 50000 个字符）。"],
    ],
    request: `curl -sS "$API_URL/submissions" \\
  ${auth} \\
  -H "Content-Type: application/json" \\
  -H "Idempotency-Key: practice-001" \\
  --data-binary @submission.json`,
    result: "HTTP 202 表示已受理。保存 data.submission_id，后续用它查询进度和报告。",
    data: receipt,
  },
  submissions: {
    fields: [["view", "传 summary 可省略源码等详细内容。省略时返回完整记录。"]],
    request: get("/submissions?view=summary"),
    result: "data 是当前账户的提交数组，按时间从新到旧排列，不分页。用每条记录的 id 查询详情。",
    data: [{ id: receipt.submission_id, problemId: "E1001", kind: "practice", status: "QUEUED" }],
  },
  submission: {
    fields: [
      ["id", "必填。将 SUB-123 换成提交时返回的 submission_id 或提交列表中的 id。只能查询本人的记录。"],
      ["status", "ACCEPTED、QUEUED、TESTING、AI_SCORING 表示处理中。建议每隔 5 秒查询一次，设置超时时间。"],
      ["停止轮询", "COMPLETED 时读取报告。PENDING_REVIEW 需等待人工复核，SYSTEM_FAILED 时可查看报告中的 grading_note 并联系教师。"],
    ],
    request: get("/submissions/SUB-123"),
    result: "返回提交快照和当前状态。scores 是各维度分数，尚无可见成绩时为 null。",
    data: { ...receipt, problemId: "E1001", scores: null },
  },
  report: {
    fields: [
      ["id", "必填。将 SUB-123 换成本人的提交编号。此接口单独需要报告查询权限。"],
      ["report_status", "completed 表示已有可见分数。pending 时 score 为 null，不能按零分处理。结合 status 判断是否还需等待。"],
      ["score_visible", "false 表示当前无权查看成绩，例如考试成绩尚未发布。"],
    ],
    request: get("/submissions/SUB-123/report"),
    result: "score 是加权总分，dimensions 包含维度、权重和评分证据。下方展示刚提交时的报告。",
    data: { ...receipt, report_status: "pending", score_visible: true, score: null, dimensions: [] },
  },
};

const errors = [
  ["400", "检查 JSON 格式、分页范围和筛选值。"],
  ["401", "检查 Bearer 前缀、完整凭证、有效期和账户状态。"],
  ["403", "核对授权范围。凭证不能提交考试，带 Origin 的写请求须与站点同源。"],
  ["404", "检查题目版本是否可用，以及提交编号是否属于当前账户。"],
  ["409", "同一幂等键已用于不同内容。新提交请更换键，重试请恢复原请求体。"],
  ["413", "缩小工程文件或请求体，文件内容合计最多 5 MiB，整次请求最多 22 MiB。"],
  ["415", "请设置 Content-Type: application/json。"],
  ["422", "按 message 补齐请求头、版本号、工程文件或验证说明。"],
  ["429", "降低查询频率，等待限额恢复或已有提交完成后再试。"],
];
</script>

<template>
  <PageHeading scene="terminal" compact>
    <h1>API 文档</h1>
    <RouterLink class="text-link" to="/developer"><Icon name="back" :size="16" />返回凭证管理</RouterLink>
  </PageHeading>
  <div class="docs">
    <nav aria-label="文档目录">
      <RouterLink to="#start">快速开始</RouterLink>
      <RouterLink v-for="item in endpoints" :key="item.id" :to="'#' + item.id">{{ item.title }}</RouterLink>
      <RouterLink to="#errors">限额与错误处理</RouterLink>
    </nav>
    <article>
      <section id="start">
        <h2>快速开始</h2>
        <p>先在<RouterLink class="text-link" to="/developer">凭证管理</RouterLink>创建凭证。只查题目时勾选「题目读取」即可。要跑通下方从选题到获取报告的流程，请勾选全部四项权限，包括默认未选的「练习提交」。</p>
        <p>凭证明文仅显示一次。请妥善保存，勿写入前端代码或提交到仓库。凭证摘要无法用于鉴权。</p>
        <p>在同一个 Bash 终端依次运行示例。执行下方命令后粘贴完整凭证并回车，输入时不会显示字符。</p>
        <ApiExample label="Bash · 配置地址与凭证" :code="setup" />
        <p>每次请求都要带上 <code>Authorization: Bearer &lt;完整凭证&gt;</code>。先运行下方题目查询，确认 HTTP 200 且 <code>code</code> 为 <code>OK</code>。响应还包含提示 <code>message</code>、结果 <code>data</code> 和排错用的 <code>request_id</code>。</p>
      </section>
      <section v-for="item in endpoints" :id="item.id" :key="item.id">
        <h2>{{ item.title }}</h2>
        <div class="signature">
          <span class="tag" :class="item.method === 'GET' ? 'green' : 'blue'">{{ item.method }}</span>
          <code>{{ item.path }}</code>
          <span class="scope"><Icon name="key" :size="14" />{{ item.scope }}</span>
        </div>
        <dl>
          <div v-for="[key, description] in guides[item.id].fields" :key="key">
            <dt>{{ key }}</dt><dd>{{ description }}</dd>
          </div>
        </dl>
        <template v-if="item.id === 'submit'">
          <p>将下方示例保存为 <code>submission.json</code>，用修改后的完整工程和真实说明替换示例内容。运行命令会创建一份练习提交。</p>
          <ApiExample label="submission.json" :code="JSON.stringify(body, null, 2)" />
        </template>
        <ApiExample :label="'cURL · ' + item.title" :code="guides[item.id].request" />
        <p>{{ guides[item.id].result }}</p>
        <details>
          <summary>查看响应示例（data 节选）</summary>
          <ApiExample label="JSON" :code="JSON.stringify(guides[item.id].data, null, 2)" />
        </details>
      </section>
      <section id="errors">
        <h2>限额与错误处理</h2>
        <p>每个凭证的所有 GET 请求合计每分钟最多 60 次。每分钟最多接收 10 份新提交，同时最多 5 份未完成提交，含待复核记录。账户也有练习限额，多个凭证共用。</p>
        <p>失败时查看 HTTP 状态码和 <code>message</code>。向维护人员提供 <code>request_id</code> 即可定位请求，请勿发送凭证明文。</p>
        <dl>
          <div v-for="[status, detail] in errors" :key="status">
            <dt>HTTP {{ status }}</dt><dd>{{ detail }}</dd>
          </div>
        </dl>
      </section>
    </article>
  </div>
</template>

<style scoped>
.docs { display: grid; grid-template-columns: 180px minmax(0, 880px); gap: clamp(28px, 5vw, 84px); color: var(--secondary); overflow-wrap: anywhere; }
nav { position: sticky; top: 24px; align-self: start; display: grid; gap: 4px; border-left: 1px solid var(--line); }
nav a { padding: 9px 15px; border-radius: 0 8px 8px 0; }
nav a:hover, nav a:focus-visible, summary:hover { color: var(--blue); background: var(--ice); }
section + section { margin-top: 28px; padding-top: 28px; border-top: 1px solid var(--line); }
h2 { font-size: 20px; }
.signature, .scope { display: flex; align-items: center; gap: 8px; }
.signature { flex-wrap: wrap; margin-bottom: 16px; }
.scope { font: 13px var(--mono); color: var(--secondary); margin-left: auto; }
code, dt { font: 13px/1.7 var(--mono); color: var(--ink); }
.signature code { font-size: 15px; font-weight: 600; }
p code { background: #f1f5fb; border-radius: 4px; padding: 2px 4px; }
dl > div { display: grid; grid-template-columns: 165px 1fr; gap: 12px; padding: 7px 0; line-height: 1.7; }
dd { margin: 0; }
summary { width: fit-content; cursor: pointer; color: var(--blue); font-size: 13px; }
@media (max-width: 900px) {
  .docs { grid-template-columns: minmax(0, 1fr); gap: 20px; }
  nav { position: static; display: flex; flex-wrap: wrap; border: 0; gap: 6px; }
  nav a { padding: 6px 9px; background: var(--ice); border-radius: 6px; font-size: 13px; }
}
@media (max-width: 600px) {
  dl > div { grid-template-columns: minmax(0, 1fr); gap: 2px; }
  .scope { width: 100%; }
  .signature code { font-size: 13px; }
}
</style>

<script setup lang="ts">
import LoadState from "../components/LoadState.vue";
import PageHeading from "../components/PageHeading.vue";
import { ref, onMounted, onBeforeUnmount } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { request } from "../services/api";
import { errorText, showError } from "../services/management";
import type { ApiKey } from "../types";
import Icon from "../components/Icon.vue";
const loadError = ref("");
const keys = ref<ApiKey[]>();
const dialog = ref(false);
const name = ref("");
const days = ref(30);
const scopes = ref(["problems:read", "submissions:read", "reports:read"]);
const secret = ref("");
const secretDialog = ref(false);
const busy = ref(false);
const navigator = window.navigator;
const expired = (value: string) => Date.parse(value) < Date.now();
async function load() {
  loadError.value = "";
  try { keys.value = await request<ApiKey[]>("GET", "/api-keys"); }
  catch (e) { loadError.value = errorText(e); }
}
async function create() {
  if (!name.value.trim() || !scopes.value.length || !Number.isInteger(days.value) || days.value < 1 || days.value > 365)
    return ElMessage.warning("请填写名称、1 至 365 天的有效期并选择授权范围");
  busy.value = true;
  try {
    const {secret: raw, ...key} = await request<ApiKey & {secret:string}>("POST", "/api-keys", {
      name: name.value.trim(), days:days.value, scopes:scopes.value,
    });
    keys.value = [...(keys.value || []), key];
    secret.value = raw;
    dialog.value = false;
    secretDialog.value = true;
    name.value = "";
  } catch (e) { showError(e); } finally { busy.value = false; }
}
async function revoke(id: string) {
  try {
    await ElMessageBox.confirm("撤销后凭证立即失效。", "撤销凭证", {type:"warning"});
    await request("DELETE", "/api-keys/" + encodeURIComponent(id));
    await load();
    ElMessage.success("凭证已撤销");
  } catch(e) { showError(e); }
}
const copied = ref("");
let copyTimer: number;
async function copy(value: string) {
  try {
    await navigator.clipboard.writeText(value);
    copied.value = value === sample ? "sample" : "secret";
    clearTimeout(copyTimer);
    copyTimer = window.setTimeout(() => { copied.value = ""; }, 1800);
  } catch { ElMessage.warning("当前浏览器无法使用剪贴板，请选中文字复制"); }
}
onMounted(load);
onBeforeUnmount(() => clearTimeout(copyTimer));
const sample = `curl "${location.origin}/api/v1/problems?view=summary&page_size=100" \\\n  -H "Authorization: Bearer <YOUR_API_KEY>"`;
</script>
<template>
  <PageHeading scene="terminal">
    <div><h1>开放 API 与凭证</h1></div>
    <el-button type="primary" @click="dialog = true"
      ><Icon name="plus" :size="16" />创建凭证</el-button
    >
  </PageHeading>
  <div class="api-limits">
    <span><Icon name="activity" />每个凭证每分钟可读取 <b>60 次</b></span>
    <span><Icon name="shield" />授权范围不超过所属账户权限</span>
  </div>
  <section class="panel">
    <div class="panel-heading">
      <h2>我的 API 凭证</h2>
    </div>
    <LoadState v-if="!keys || loadError" :error="loadError" @retry="load" />
    <div v-else class="table-scroll">
      <table v-if="keys.length" class="stacked-table">
        <thead>
          <tr>
            <th>名称</th>
            <th>凭证摘要</th>
            <th>授权范围</th>
            <th>有效期</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="k in keys" :key="k.id">
            <td>
              <b>{{ k.name }}</b>
            </td>
            <td data-label="凭证摘要" class="mono">{{ k.prefix }}</td>
            <td data-label="授权范围">
              <span class="tiny">{{ k.scopes.join(" / ") }}</span>
            </td>
            <td data-label="有效期">{{ k.expires }}</td>
            <td data-label="状态">
              <span
                class="tag"
                :class="k.revoked || expired(k.expires) ? 'gray' : 'green'"
                >{{
                  k.revoked ? "已撤销" : expired(k.expires) ? "已过期" : "有效"
                }}</span
              >
            </td>
            <td data-label="操作">
              <button
                class="text-link danger"
                :disabled="k.revoked"
                @click="revoke(k.id)"
              >
                撤销
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <el-empty v-if="!keys.length" description="还没有 API 凭证"
        ><el-button @click="dialog = true">创建第一个凭证</el-button></el-empty
      >
    </div>
  </section>
  <div class="api-doc-grid">
    <section class="panel form-panel">
      <h2>获取可用题目</h2>
      <p class="muted">使用题目读取权限，按返回的题目编号获取完整工程。</p>
      <div class="code-block-header">
        <span>GET /api/v1/problems</span
        ><button
          class="icon-btn"
          :aria-label="copied === 'sample' ? '已复制' : '复制 API 示例'"
          @click="copy(sample)"
        >
          <Icon :name="copied === 'sample' ? 'success' : 'copy'" :size="16" />
        </button>
      </div>
      <pre class="api-code">{{ sample }}</pre>
    </section>
    <section class="panel form-panel">
      <h2>最小接口契约</h2>
      <div
        v-for="[method, path, desc] in [
          ['GET', '/problems', '查询授权题目与版本'],
          ['POST', '/submissions', '幂等提交个人练习'],
          ['GET', '/submissions/{id}', '获取提交状态'],
          ['GET', '/submissions/{id}/report', '获取报告，未就绪时 score=null'],
        ]"
        :key="path + method"
        class="endpoint"
      >
        <span class="tag" :class="method === 'GET' ? 'green' : 'blue'">{{
          method
        }}</span
        ><code>{{ path }}</code>
        <p>{{ desc }}</p>
      </div>
      <details>
        <summary>请求格式与限制</summary>
        <p>统一前缀 /api/v1，响应包含 code、message、data、request_id。</p>
        <p>每个凭证每分钟可提交 10 次，同时可保留 5 份待处理提交。</p>
      </details>
    </section>
  </div>
  <el-dialog v-model="dialog" title="创建 API 凭证" width="520px"
    ><el-form label-position="top"
      ><el-form-item label="凭证名称"
        ><el-input
          v-model="name"
          placeholder="例如：课程练习工具"
          maxlength="40" /></el-form-item
      ><el-form-item label="有效天数"><el-input-number v-model="days" :min="1" :max="365" /></el-form-item
      ><el-form-item label="授权范围"
        ><el-checkbox-group v-model="scopes"
          ><el-checkbox value="problems:read">题目读取</el-checkbox
          ><el-checkbox value="submissions:write">练习提交</el-checkbox
          ><el-checkbox value="submissions:read"
            >提交状态查询</el-checkbox
          ><el-checkbox value="reports:read">报告查询</el-checkbox></el-checkbox-group
        ></el-form-item
      ></el-form
    ><template #footer
      ><el-button @click="dialog = false">取消</el-button
      ><el-button type="primary" :loading="busy" @click="create"
        >创建凭证</el-button
      ></template
    ></el-dialog
  ><el-dialog
    v-model="secretDialog"
    title="保存你的凭证"
    width="560px"
    @closed="secret = ''; copied = ''"
    ><el-alert
      title="明文仅显示这一次，关闭后将无法再次查看。"
      type="warning"
      :closable="false"
    />
    <div class="secret-value">
      <code>{{ secret }}</code>
    </div>
    <el-button
      @click="copy(secret)"
      ><Icon :name="copied === 'secret' ? 'success' : 'copy'" :size="16" />{{ copied === 'secret' ? '已复制' : '复制凭证' }}</el-button
    >

    <template #footer
      ><el-button type="primary" @click="secretDialog = false"
        >我已保存</el-button
      ></template
    ></el-dialog
  >
</template>

<style scoped>
.api-limits { display: flex; flex-wrap: wrap; gap: 12px 36px; margin-bottom: 26px; color: var(--secondary); font-size: 14px; }
.api-limits span { display: flex; align-items: center; gap: 7px; }
.api-limits svg { color: #129b92; }
.api-limits b { color: var(--ink); }
.api-doc-grid { grid-template-columns: minmax(0,1.1fr) minmax(0,1fr); gap: 36px; border-top: 1px solid var(--line); }
.api-doc-grid .form-panel { min-width: 0; padding: 24px 0 0; overflow-wrap: anywhere; }
.api-doc-grid h2 { font-size: 18px; color: var(--ink); }
.api-doc-grid details { font-size: 14px; line-height: 1.7; color: var(--secondary); }
.api-doc-grid summary { padding: 16px 0; cursor: pointer; color: var(--blue); }
.code-block-header { color: #c0dbff; background: #233858; border: 0; padding: 6px 14px; border-radius: 12px 12px 0 0; font-family: monospace; }
.code-block-header button { color: white; }
.code-block-header button:hover { background: #ffffff1f; }
.api-code { color: #cdeafe; border-radius: 0 0 12px 12px; white-space: pre-wrap; }
.endpoint code { color: var(--ink); font-size: 13px; }
.endpoint p { color: var(--secondary); font-size: 13px; }
@media (max-width: 1024px) {
  .api-doc-grid { grid-template-columns: minmax(0,1fr); gap: 6px; margin-top: 12px; }
  .api-limits { font-size: 13px; margin-bottom: 20px; }
}
</style>

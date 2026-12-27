import { createApp } from "vue";
import {
  ElAlert, ElButton, ElCheckbox, ElCheckboxGroup, ElDatePicker, ElDialog,
  ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm, ElFormItem,
  ElInput, ElInputNumber, ElLoading, ElMessage, ElOption, ElOptionGroup,
  ElPagination, ElProgress, ElRadioButton, ElRadioGroup, ElSelect, ElStep,
  ElSteps, ElSwitch, ElTree, provideGlobalConfig,
} from "element-plus";
import zhCn from "element-plus/es/locale/lang/zh-cn";
import "element-plus/dist/index.css";
import "./style.css";
import "./personal.css";
import "./pages.css";
import App from "./App.vue";
import { router } from "./router";
import { connectPlatform } from "./services/platform";
import { api } from "./services/api";
import { state } from "./store";

// Classroom LAN hosts can provide secure random bytes over HTTP even when randomUUID is unavailable.
if (typeof crypto.randomUUID !== "function") {
  Object.defineProperty(crypto, "randomUUID", { value: () => {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
    return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join("-");
  }});
}
async function start() {
  if (import.meta.env.VITE_USE_MOCK !== "true") {
    await connectPlatform(api, state);
  }
  const app = createApp(App).use(router).use(ElLoading);
  provideGlobalConfig({ locale: zhCn }, app, true);
  const components = {
    ElAlert, ElButton, ElCheckbox, ElCheckboxGroup, ElDatePicker, ElDialog,
    ElDropdown, ElDropdownItem, ElDropdownMenu, ElEmpty, ElForm, ElFormItem,
    ElInput, ElInputNumber, ElOption, ElOptionGroup, ElPagination, ElProgress,
    ElRadioButton, ElRadioGroup, ElSelect, ElStep, ElSteps, ElSwitch, ElTree,
  };
  for (const [name, component] of Object.entries(components)) app.component(name, component);
  await router.isReady();
  router.onError(error => ElMessage.error(error.message || "页面加载失败，请重试"));
  app.mount("#app");
}
void start().catch((error) => {
  const retry = document.querySelector<HTMLButtonElement>("#retry");
  if (retry) {
    retry.hidden = false;
    if ([403, 404, 409].includes(error.status)) {
      retry.textContent = error.message + " · 返回首页";
      retry.onclick = () => location.replace("/");
    } else retry.onclick = () => location.reload();
  }
});

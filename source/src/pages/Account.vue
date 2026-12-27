<script setup lang="ts">
import { ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { applyAccount } from "../store";
import { platform } from "../services/platform";
import { api, request } from "../services/api";
import Icon from "../components/Icon.vue";
import CodeScene from "../components/CodeScene.vue";
const route = useRoute(),
  router = useRouter();
const register = ref(route.query.mode === "register"),
  inviteRequired = ref(false),
  invite = ref(""),
  username = ref(""),
  password = ref(""),
  confirmation = ref(""),
  nickname = ref(""),
  remember = ref(false),
  busy = ref(false),
  error = ref("");
const errors = ref<Record<string, string>>({});
watch(register, async (creating) => {
  if (!creating || !platform) return;
  try {
    const policy = await request<{ invite_required: boolean }>("GET", "/auth/registration");
    inviteRequired.value = policy.invite_required;
  } catch (e) {
    error.value = (e as Error).message;
  }
}, { immediate: true });
function switchMode(value: boolean) {
  register.value = value;
  password.value = confirmation.value = error.value = "";
  errors.value = {};
}
function destination() {
  const value = String(route.query.redirect || "/");
  return value.startsWith("/") &&
    !value.startsWith("//") && !value.includes("\\") &&
    !value.startsWith("/login")
    ? value
    : "/";
}
async function auth() {
  if (busy.value) return;
  errors.value = {};
  error.value = "";
  if (!/^[a-zA-Z0-9_]{4,32}$/.test(username.value.trim()))
    errors.value.username = "请输入 4–32 位字母、数字或下划线";
  if (password.value.length < 8 || password.value.length > 64)
    errors.value.password = "请输入 8–64 位密码";
  if (register.value && !nickname.value.trim())
    errors.value.nickname = "请填写昵称";
  if (register.value && inviteRequired.value && !invite.value.trim())
    errors.value.invite = "请输入老师提供的班级邀请码";
  if (register.value && confirmation.value !== password.value)
    errors.value.confirmation = "两次输入的密码不一致";
  if (Object.keys(errors.value).length) return;
  busy.value = true;
  try {
    const profile = register.value
      ? await api.register(
          username.value.trim(),
          password.value,
          nickname.value.trim(),
          remember.value,
          invite.value.trim(),
        )
      : await api.login(username.value.trim(), password.value, remember.value);
    applyAccount(profile);
    password.value = confirmation.value = "";
    await router.replace(destination());
    ElMessage.success(register.value ? "账户已创建" : "登录成功");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="account-entry">
    <section class="account-art">
      <div class="account-wordmark">
        <img src="/codelab.svg" class="brand-mark" alt="" />CodeLab
      </div>
      <div class="account-art-title">
        <h1>AI Coding<br />工程实践空间</h1>
        <CodeScene />
      </div>
    </section>
    <section class="account-form-wrap">
      <div class="account-form-box">
        <div class="account-tabs" :class="{ registering: register }" role="tablist" aria-label="账户操作">
          <button
            role="tab"
            :aria-selected="!register"
            :class="{ active: !register }"
            @click="switchMode(false)"
          >
            登录</button
          ><button
            role="tab"
            :aria-selected="register"
            :class="{ active: register }"
            @click="switchMode(true)"
          >
            注册
          </button>
        </div>
        <h1 :key="String(register)">{{ register ? "创建账户" : "欢迎回来" }}</h1>
        <form @submit.prevent="auth" novalidate class="account-fields">
          <label
            >用户名<el-input
              v-model="username"
              autocomplete="username"
              maxlength="32"
              placeholder="输入用户名"
              :aria-invalid="!!errors.username"
            /><span v-if="errors.username" class="field-error">{{
              errors.username
            }}</span></label
          >
          <label v-if="register"
            >昵称<el-input
              v-model="nickname"
              autocomplete="nickname"
              maxlength="24"
              placeholder="希望大家如何称呼你"
            /><span v-if="errors.nickname" class="field-error">{{
              errors.nickname
            }}</span></label
          >
          <label
            >密码<el-input
              v-model="password"
              type="password"
              show-password
              :autocomplete="register ? 'new-password' : 'current-password'"
              maxlength="64"
              placeholder="输入密码"
              :aria-invalid="!!errors.password"
            /><span v-if="errors.password" class="field-error">{{
              errors.password
            }}</span></label
          >
          <label v-if="register"
            >确认密码<el-input
              v-model="confirmation"
              type="password"
              show-password
              autocomplete="new-password"
              placeholder="再次输入密码"
            /><span v-if="errors.confirmation" class="field-error">{{
              errors.confirmation
            }}</span></label
          >
          <label v-if="register && inviteRequired">
            班级邀请码
            <el-input v-model="invite" autocomplete="off" maxlength="32" placeholder="班级邀请码" />
            <span v-if="errors.invite" class="field-error">{{ errors.invite }}</span>
          </label>
          <el-checkbox v-model="remember">保持登录</el-checkbox>
          <p v-if="error" role="alert" class="field-error account-error">
            {{ error }}
          </p>
          <el-button
            native-type="submit"
            type="primary"
            :loading="busy"
            class="full-width"
            >{{ register ? "创建并进入" : "登录"
            }}<Icon name="arrow" :size="17"
          /></el-button>
        </form>
      </div>
    </section>
  </div>
</template>

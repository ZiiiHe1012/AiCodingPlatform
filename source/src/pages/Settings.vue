<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { UserRound } from "lucide-vue-next";
import { state, applyAccount } from "../store";
import { platform } from "../services/platform";
import { ApiError } from "../services/api";
import {
  signOut,
  updateProfile,
  changeLocalPassword,
  avatarColors,
} from "../services/accounts";
import Icon from "../components/Icon.vue";
import ProfileAvatar from "../components/ProfileAvatar.vue";
import ProfileLandscape from "../components/ProfileLandscape.vue";

const router = useRouter();
const security = ref(false);
const roleName = computed(() => ({ student: "学生", teacher: "教师", admin: "管理员" })[state.role]);
const nickname = ref(state.name);
const displayName = computed(() => nickname.value.trim() || state.name);
const bio = ref(state.profile?.bio || ""),
  className = ref(state.profile?.className || ""),
  avatar = ref(state.profile?.avatar || "blue"),
  skills = ref([...(state.profile?.skills || [])]);
const oldPassword = ref(""),
  newPassword = ref(""),
  newConfirmation = ref(""),
  profileBusy = ref(false),
  passwordBusy = ref(false),
  logoutBusy = ref(false),
  passwordError = ref("");
const colorNames = ["蓝色", "薄荷", "紫色", "琥珀", "玫瑰", "石板"];

function switchTab(event: KeyboardEvent) {
  const tabs = (event.currentTarget as HTMLElement).querySelectorAll("button");
  security.value = !security.value;
  tabs[Number(security.value)].focus();
}

async function saveProfile() {
  if (profileBusy.value) return;
  profileBusy.value = true;
  try {
    const save = platform?.live ? platform.updateProfile : updateProfile;
    applyAccount(
      await save({
        nickname: nickname.value,
        bio: bio.value,
        className: className.value,
        avatar: avatar.value,
        skills: skills.value,
      }),
    );
    ElMessage.success("个人资料已保存");
  } catch (e) {
    ElMessage.error((e as Error).message);
  } finally {
    profileBusy.value = false;
  }
}
async function changePassword() {
  if (passwordBusy.value) return;
  passwordError.value = "";
  if (newPassword.value !== newConfirmation.value) {
    passwordError.value = "两次输入的新密码不一致";
    return;
  }
  passwordBusy.value = true;
  try {
    if (platform?.live) await platform.changePassword(oldPassword.value, newPassword.value);
    else await changeLocalPassword(oldPassword.value, newPassword.value);
    applyAccount(null);
    oldPassword.value = newPassword.value = newConfirmation.value = "";
    await router.replace("/login");
    ElMessage.success("密码已修改，请重新登录");
  } catch (e) {
    passwordError.value = (e as Error).message;
  } finally {
    passwordBusy.value = false;
  }
}
async function logout(create = false) {
  if (logoutBusy.value) return;
  logoutBusy.value = true;
  try {
    await platform?.logout().catch(error => {
      if (!(error instanceof ApiError && error.status === 401)) throw error;
    });
    signOut();
    applyAccount(null);
    await router.replace(create ? "/login?mode=register" : "/login");
  } catch (error) {
    ElMessage.error((error as Error).message);
  } finally {
    logoutBusy.value = false;
  }
}
</script>

<template>
  <div class="settings-page">
    <header class="settings-cover">
      <ProfileLandscape />
      <div class="settings-inner settings-identity">
        <ProfileAvatar :name="displayName" :color="avatar" :size="96" />
        <div class="settings-name">
          <h1 :title="displayName">{{ displayName }}</h1>
          <div>
            <span :title="state.profile?.username">@{{ state.profile?.username }}</span>
            <span>{{ roleName }}</span>
          </div>
        </div>
      </div>
    </header>

    <div class="settings-inner">
      <div class="settings-navigation">
        <div
          role="tablist"
          aria-label="个人设置"
          class="settings-tabs"
          :class="{ security }"
          @keydown.left.prevent="switchTab"
          @keydown.right.prevent="switchTab"
        >
          <button
            id="profile-tab"
            role="tab"
            aria-controls="profile-panel"
            :aria-selected="!security"
            :tabindex="security ? -1 : 0"
            @click="security = false"
          >
            <UserRound :size="18" :stroke-width="1.8" aria-hidden="true" />个人资料
          </button>
          <button
            id="security-tab"
            role="tab"
            aria-controls="security-panel"
            :aria-selected="security"
            :tabindex="security ? 0 : -1"
            @click="security = true"
          >
            <Icon name="shield" />账户安全
          </button>
        </div>
        <RouterLink to="/" class="settings-home">
          <span>返回</span>{{ state.role === "student" ? "个人主页" : "教学工作台" }}
          <Icon name="diagonal" :size="16" />
        </RouterLink>
      </div>

      <section v-show="!security" id="profile-panel" role="tabpanel" aria-labelledby="profile-tab">
        <form @submit.prevent="saveProfile" class="settings-form">
          <div class="avatar-options" role="group" aria-label="头像颜色">
            <span>头像颜色</span>
            <button
              v-for="(color, i) in avatarColors"
              :key="color"
              type="button"
              :class="'avatar-' + color"
              :title="colorNames[i]"
              :aria-label="colorNames[i] + '头像'"
              :aria-pressed="avatar === color"
              @click="avatar = color"
            >
              <Icon v-if="avatar === color" name="check" :size="15" />
            </button>
          </div>
          <label class="settings-field">
            <span class="editable-caption">昵称<Icon name="edit" :size="14" /></span>
            <el-input v-model="nickname" autocomplete="nickname" maxlength="24" placeholder="输入昵称" />
          </label>
          <label class="settings-field">
            <span class="editable-caption">所属班级<Icon name="edit" :size="14" /></span>
            <el-input v-model="className" maxlength="40" placeholder="填写你所属的班级" />
          </label>
          <label class="settings-field full-field">
            个人简介
            <span class="field-count" aria-hidden="true">{{ bio.length }} / 120</span>
            <el-input
              v-model="bio"
              type="textarea"
              :autosize="{ minRows: 2 }"
              maxlength="120"
              placeholder="写下你关注的方向"
            />
          </label>
          <div class="settings-field full-field">
            <label for="profile-skills">技术标签</label>
            <span class="field-count" aria-hidden="true">{{ skills.length }} / 5</span>
            <el-select
              id="profile-skills"
              v-model="skills"
              multiple
              filterable
              allow-create
              default-first-option
              :multiple-limit="5"
              placeholder="选择或输入技术标签"
            >
              <el-option
                v-for="skill in ['Vue', 'React', 'TypeScript', 'Python', 'Java', 'Node.js', '软件测试', '工程设计']"
                :key="skill"
                :value="skill"
              />
            </el-select>
          </div>
          <div class="settings-actions">
            <el-button type="primary" native-type="submit" :loading="profileBusy">
              <Icon v-if="!profileBusy" name="check" />保存资料
            </el-button>
          </div>
        </form>
      </section>

      <section v-show="security" id="security-panel" role="tabpanel" aria-labelledby="security-tab">
        <div class="security-heading">
          <h2>{{ state.profile?.demo ? "体验账户" : "修改密码" }}</h2>
          <button type="button" class="settings-logout" :disabled="logoutBusy" @click="logout()">
            <Icon name="logout" :size="17" />{{ logoutBusy ? "正在退出…" : "退出登录" }}
          </button>
        </div>
        <form v-if="!state.profile?.demo" @submit.prevent="changePassword" class="settings-form">
          <label class="settings-field full-field">
            原密码
            <el-input
              v-model="oldPassword"
              type="password"
              show-password
              autocomplete="current-password"
              placeholder="输入当前密码"
            />
          </label>
          <label class="settings-field">
            新密码
            <el-input
              v-model="newPassword"
              type="password"
              show-password
              autocomplete="new-password"
              placeholder="8–64 位密码"
            />
          </label>
          <label class="settings-field">
            确认新密码
            <el-input
              v-model="newConfirmation"
              type="password"
              show-password
              autocomplete="new-password"
              placeholder="再次输入新密码"
            />
          </label>
          <p v-if="passwordError" class="field-error full-field" role="alert">{{ passwordError }}</p>
          <div class="settings-actions">
            <el-button type="primary" native-type="submit" :loading="passwordBusy">修改并重新登录</el-button>
          </div>
        </form>
        <el-button v-else type="primary" @click="logout(true)">注册个人账户</el-button>
      </section>
    </div>
  </div>
</template>

<style>
.main-shell:has(.settings-page) {
  background: white;
}
.page-main:has(.settings-page) {
  padding: 0;
  max-width: none;
}
.settings-page {
  --ink: #172b50;
  --field-rule: #dfe6f1;
  --gutter: clamp(28px, 6vw, 90px);
  color: var(--ink);
  padding-bottom: 36px;
}
.settings-cover {
  position: relative;
  overflow: hidden;
  background: linear-gradient(105deg, #f3f8ff 6%, #e6f2ff 47%, #c6e5ff 100%);
}
.settings-inner {
  width: min(880px, 100% - var(--gutter) * 2);
  margin: 0 auto;
}
.settings-identity {
  position: relative;
  height: clamp(172px, 15vw, 220px);
  display: flex;
  align-items: center;
  gap: 24px;
}
.settings-identity .personal-avatar {
  border-radius: 50%;
  border: 4px solid white;
  box-shadow: 0 6px 24px #244da71a, 0 1px 4px #25468a0d;
  transition: background-color .28s, color .28s;
}
.settings-name {
  min-width: 0;
  max-width: 46%;
}
.settings-name h1,
.settings-name span:first-child {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.settings-name h1 {
  font-size: clamp(26px, 2.2vw, 34px);
  color: var(--ink);
  line-height: 1.3;
  margin: 0 0 10px;
}
.settings-name > div {
  display: flex;
  align-items: center;
  color: #506889;
}
.settings-name span:last-child {
  flex: none;
  display: flex;
  align-items: center;
}
.settings-name span:last-child::before {
  content: "";
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: currentColor;
  margin: 0 12px;
}
.settings-navigation, .security-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.settings-navigation {
  border-bottom: 1px solid var(--line);
}
.settings-tabs {
  position: relative;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--tabs-gap);
  --tabs-gap: 36px;
}
.settings-tabs button {
  color: #60718b;
  background: none;
  border: 0;
  padding: 0;
  height: 68px;
  font-weight: 500;
  font-size: 16px;
  outline-offset: -2px;
}
.settings-tabs button[aria-selected="true"] {
  color: var(--blue);
  font-weight: 600;
}
.settings-tabs::after {
  content: "";
  position: absolute;
  bottom: -1px;
  width: calc((100% - var(--tabs-gap)) / 2);
  height: 3px;
  background: var(--blue);
  border-radius: 3px;
  transition: transform .26s var(--ease-out);
}
.settings-tabs.security::after {
  transform: translateX(calc(100% + var(--tabs-gap)));
}
.settings-home {
  display: flex;
  align-items: center;
  font-size: 13px;
  color: #596c89;
  padding-block: 12px;
}
.settings-home svg {
  margin-left: 4px;
  transition: transform .2s var(--ease-out);
}
.settings-home:hover, .settings-tabs button:hover {
  color: var(--blue);
}
.settings-home:hover svg {
  transform: translate(2px, -2px);
}
.settings-page [role="tabpanel"] {
  animation: reveal .24s var(--ease-out);
}
.settings-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: clamp(22px, 3.3vh, 34px) 48px;
  padding-top: clamp(24px, 3.5vh, 36px);
}
.security-heading h2 {
  margin: 0;
  font-size: 18px;
}
.settings-form .full-field, .settings-actions, .avatar-options {
  grid-column: 1 / -1;
}
.avatar-options {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}
.avatar-options > span {
  margin-right: 14px;
}
.avatar-options > button {
  --swatch: #477cf0;
  position: relative;
  border: 0;
  border-radius: 50%;
  padding: 0;
  background: none;
  width: 36px;
  height: 36px;
  color: white;
}
.avatar-options > button.avatar-mint { --swatch: #37b29b; }
.avatar-options > button.avatar-violet { --swatch: #9570e7; }
.avatar-options > button.avatar-amber { --swatch: #f5ae43; }
.avatar-options > button.avatar-rose { --swatch: #ee7795; }
.avatar-options > button.avatar-slate { --swatch: #75869f; }
.avatar-options > button::before {
  content: "";
  position: absolute;
  inset: 6px;
  border-radius: 50%;
  background: var(--swatch);
  transition: transform .18s, box-shadow .18s;
}
.avatar-options > button:hover::before {
  transform: scale(1.1);
}
.avatar-options > button[aria-pressed="true"]::before {
  box-shadow: 0 0 0 3px white, 0 0 0 5px var(--swatch);
}
.avatar-options svg {
  position: relative;
  stroke-width: 3;
  animation: reveal .18s var(--ease-out);
}
.settings-field {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-weight: 600;
  min-width: 0;
  border-bottom: 1px solid var(--field-rule);
  transition: border-color .16s;
}
.settings-field:hover {
  border-color: #aebfd9;
}
.settings-field:focus-within {
  color: var(--blue);
}
.settings-field::after {
  content: "";
  position: absolute;
  inset: auto 0 -1px;
  background: var(--blue);
  height: 2px;
  transform: scaleX(0);
  transform-origin: left;
  transition: transform .26s var(--ease-out);
}
.settings-field:focus-within::after {
  transform: scaleX(1);
}
.field-count {
  position: absolute;
  right: 0;
  font-size: 12px;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
  color: var(--muted);
}
.settings-field :is(.el-input__wrapper, .el-textarea__inner, .el-select__wrapper) {
  box-shadow: none !important;
  border-radius: 0;
  padding: 7px 0 10px;
  font-size: 15px;
  font-weight: 400;
  line-height: 1.65;
  min-height: 42px;
  --el-text-color-regular: #384e6b;
}
.settings-field .el-input__inner {
  height: auto;
  line-height: 1.65;
}
.settings-field .el-textarea__inner {
  resize: none;
  outline: none;
}
.editable-caption {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  cursor: text;
}
.editable-caption svg { color: #8194b0; }
.settings-field:is(:hover, :focus-within) .editable-caption svg {
  color: var(--blue);
}
.settings-field .el-select__input:focus-visible {
  outline: none;
}
.settings-field .el-select__selection {
  margin: 0;
  gap: 8px;
}
.settings-field .el-select__tags-text {
  overflow-wrap: anywhere;
}
.settings-field .el-tag {
  background-color: #eef4ff;
  color: #325cc8;
  border: 0;
  border-radius: 7px;
  padding-inline: 10px;
  font-size: 13px;
  height: 28px;
}
.settings-field .el-tag__close {
  color: #5173c2;
}
.settings-field .el-tag__close:hover {
  color: white;
  background: var(--blue);
}
.settings-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 4px;
}
.settings-actions .el-button {
  height: 43px;
  min-width: 124px;
  font-size: 14px;
  border-radius: 10px;
  padding-inline: 22px;
}
.security-heading {
  padding-top: 20px;
}
.security-heading + .el-button { margin-top: 20px; }
#security-panel .settings-form { padding-top: 18px; }
.settings-logout {
  background: none;
  border: 0;
  color: #c54454;
  padding: 12px 0;
}
.settings-logout:hover { color: #a1263b; }
@media (max-width: 1024px) {
  .settings-page { --gutter: 32px; }
  .settings-form { column-gap: 28px; }
  .settings-identity { gap: 18px; }
}
@media (min-width: 621px) and (max-height: 810px) {
  .settings-page { padding-bottom: 20px; }
  .settings-identity { height: clamp(144px, 100dvh - 574px, 188px); }
  .settings-tabs button { height: 58px; }
  .settings-form { padding-top: 22px; row-gap: 22px; }
}
@media (max-width: 620px) {
  .settings-page { --gutter: 20px; }
  .settings-identity { height: 146px; gap: 12px; }
  .settings-identity .personal-avatar {
    width: 66px !important;
    height: 66px !important;
    font-size: 24px !important;
    border-width: 3px;
  }
  .settings-name { max-width: 49%; }
  .settings-name h1 { font-size: 22px; margin-bottom: 6px; }
  .settings-name > div { font-size: 12px; }
  .settings-name span:last-child::before { margin-inline: 8px; }
  .settings-tabs { --tabs-gap: 22px; }
  .settings-tabs button { font-size: 15px; height: 56px; gap: 5px; }
  .settings-home span { display: none; }
  .settings-form { grid-template-columns: minmax(0, 1fr); gap: 20px; padding-top: 20px; }
  .settings-actions .el-button { width: 100%; }
  .settings-field { gap: 2px; }
  .settings-field :is(.el-input__inner, .el-textarea__inner, .el-select__input) { font-size: 16px; }
  .avatar-options { gap: min(2vw, 10px); }
  .avatar-options > span { margin-right: auto; }
}
@media (max-width: 370px) {
  .settings-page { --gutter: 16px; }
  .settings-name { max-width: calc(100% - 176px); }
  .avatar-options { gap: 2px; }
  .settings-tabs button > svg { display: none; }
}
</style>

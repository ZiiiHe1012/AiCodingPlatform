<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { Camera, GraduationCap, House, LoaderCircle, Quote, Tags, UserRound } from "lucide-vue-next";
import { state, applyAccount } from "../store";
import { platform } from "../services/platform";
import { ApiError } from "../services/api";
import { signOut, updateProfile, changeLocalPassword, type ProfileChanges } from "../services/accounts";
import Icon from "../components/Icon.vue";
import ProfileAvatar from "../components/ProfileAvatar.vue";
import ProfileLandscape from "../components/ProfileLandscape.vue";
import ProfileStamp from "../components/ProfileStamp.vue";

const props = defineProps<{ editing?: boolean }>();
const router = useRouter();
const security = ref(false);
const profile = computed(() => state.profile);
const roleName = computed(() => ({ student: "学生", teacher: "教师", admin: "管理员" })[state.role]);
const homeLabel = computed(() => state.role === "student" ? "返回个人主页" : "返回教学工作台");
const passwordDialog = ref(false);
const original = state.profile!;
const draft = reactive({
  nickname: original.nickname, className: original.className, bio: original.bio,
  skills: [...original.skills], avatar: original.avatar,
});
const changes = computed(() => {
  const patch: ProfileChanges = {};
  for (const key of ["nickname", "className", "bio"] as const) {
    if (draft[key] !== original[key]) patch[key] = draft[key].trim();
  }
  if (draft.avatar !== original.avatar) patch.avatar = draft.avatar;
  if (draft.skills.length !== original.skills.length || draft.skills.some((skill, i) => skill !== original.skills[i]))
    patch.skills = draft.skills;
  return patch;
});
const avatarInput = ref<HTMLInputElement>();
const uploading = ref(false);
const oldPassword = ref(""),
  newPassword = ref(""),
  newConfirmation = ref(""),
  profileBusy = ref(false),
  passwordBusy = ref(false),
  logoutBusy = ref(false),
  passwordError = ref("");

function switchTab(event: KeyboardEvent) {
  const tabs = (event.currentTarget as HTMLElement).querySelectorAll("button");
  security.value = !security.value;
  tabs[Number(security.value)].focus();
}

function returnFromEdit() {
  if (history.state?.back === "/settings" || history.state?.back === "/") router.back();
  else router.replace("/settings");
}
async function save(changes: ProfileChanges) {
  const update = platform?.live ? platform.updateProfile : updateProfile;
  applyAccount(await update(changes));
}
async function saveProfile() {
  if (profileBusy.value || uploading.value || !draft.nickname.trim()) return;
  profileBusy.value = true;
  try {
    await save(changes.value);
    returnFromEdit();
    ElMessage.success("个人资料已保存");
  } catch (e) {
    ElMessage.error((e as Error).message);
  } finally {
    profileBusy.value = false;
  }
}
async function uploadAvatar(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || uploading.value) return;
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type))
    return ElMessage.error("请选择 JPG、PNG 或 WebP 图片");
  if (file.size > 8 * 1024 * 1024) return ElMessage.error("请选择不超过 8 MB 的图片");
  uploading.value = true;
  try {
    const image = await createImageBitmap(file).catch(() => { throw new Error("无法读取图片，请换一张试试"); });
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 256;
    const side = Math.min(image.width, image.height);
    try {
      canvas.getContext("2d")!.drawImage(image, (image.width - side) / 2, (image.height - side) / 2, side, side, 0, 0, 256, 256);
    } finally { image.close(); }
    const avatar = canvas.toDataURL("image/png");
    if (props.editing) {
      draft.avatar = avatar;
      return;
    }
    await save({ avatar });
    ElMessage.success("头像已更新");
  } catch (e) {
    ElMessage.error((e as Error).message);
  } finally {
    uploading.value = false;
  }
}
function clearPassword() {
  oldPassword.value = newPassword.value = newConfirmation.value = passwordError.value = "";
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
    clearPassword();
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
  <div v-if="profile" class="settings-page" :class="{ editing }">
    <header class="settings-cover">
      <ProfileLandscape />
      <div class="settings-inner settings-identity">
        <button class="avatar-upload" type="button" aria-label="更换头像" title="点击上传头像"
          :disabled="uploading || profileBusy" :aria-busy="uploading" @click="avatarInput?.click()">
          <ProfileAvatar :name="profile.nickname" :avatar="editing ? draft.avatar : profile.avatar" :size="96" />
          <span class="camera-badge">
            <LoaderCircle v-if="uploading" :size="17" aria-hidden="true" />
            <Camera v-else :size="17" aria-hidden="true" />
          </span>
        </button>
        <input ref="avatarInput" type="file" hidden accept="image/jpeg,image/png,image/webp" @change="uploadAvatar" />
        <div class="settings-name">
          <h1 v-if="editing">编辑资料</h1>
          <h1 v-else :title="profile.nickname">{{ profile.nickname }}</h1>
          <div>
            <span :title="profile.username">@{{ profile.username }}</span>
            <span>{{ roleName }}</span>
          </div>
        </div>
      </div>
    </header>

    <form v-if="editing" class="settings-inner profile-editor" aria-label="编辑资料" @submit.prevent="saveProfile">
      <div class="edit-row">
        <label for="profile-nickname">昵称</label>
        <el-input id="profile-nickname" v-model="draft.nickname" autocomplete="nickname" maxlength="24"
          placeholder="输入昵称" show-word-limit :disabled="profileBusy" />
      </div>
      <div class="edit-row">
        <label for="profile-class">所属班级</label>
        <el-input id="profile-class" v-model="draft.className" maxlength="40"
          placeholder="填写你所属的班级" show-word-limit :disabled="profileBusy" />
      </div>
      <div class="edit-row wide">
        <label for="profile-bio">个人简介</label>
        <el-input id="profile-bio" v-model="draft.bio" type="textarea" maxlength="120" :rows="4" resize="none"
          placeholder="写下你最近在做的项目，或感兴趣的技术方向" show-word-limit :disabled="profileBusy" />
      </div>
      <div class="edit-row wide">
        <label for="profile-skills">技术标签</label>
        <el-select id="profile-skills" v-model="draft.skills" multiple filterable allow-create default-first-option
          :multiple-limit="5" placeholder="选择或输入技术标签" :disabled="profileBusy">
          <el-option v-for="skill in ['Vue', 'React', 'TypeScript', 'Python', 'Java', 'Node.js', '软件测试', '工程设计']"
            :key="skill" :value="skill" />
        </el-select>
        <small>最多添加 5 个标签，输入后按回车添加</small>
      </div>
      <div class="settings-actions wide">
        <el-button :disabled="profileBusy" @click="returnFromEdit">取消</el-button>
        <el-button type="primary" native-type="submit" :loading="profileBusy"
          :disabled="uploading || !draft.nickname.trim() || !Object.keys(changes).length">
          <Icon v-if="!profileBusy" name="check" :size="17" />保存修改
        </el-button>
      </div>
    </form>

    <div v-else class="settings-inner">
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
        <div class="settings-links">
          <RouterLink to="/" class="settings-home" :aria-label="homeLabel" :title="homeLabel">
            <House class="home-symbol" :size="17" aria-hidden="true" />
            <span><Icon name="back" :size="16" />{{ homeLabel }}</span>
          </RouterLink>
          <RouterLink v-if="!security" to="/settings/edit" class="profile-edit-link">
            <Icon name="edit" :size="16" />编辑资料
          </RouterLink>
        </div>
      </div>

      <section v-show="!security" id="profile-panel" class="settings-grid-list" role="tabpanel" aria-labelledby="profile-tab">
        <article class="profile-story wide">
          <div>
            <h2><Quote :size="20" fill="currentColor" aria-hidden="true" />个人简介</h2>
            <p v-if="profile.bio">{{ profile.bio }}</p>
            <p v-else class="profile-empty">还没有填写个人简介</p>
          </div>
          <ProfileStamp />
        </article>
        <article class="profile-fact">
          <span class="fact-icon"><UserRound :size="23" aria-hidden="true" /></span>
          <div>
            <h2>昵称</h2>
            <p>{{ profile.nickname }}</p>
          </div>
        </article>
        <article class="profile-fact classroom">
          <span class="fact-icon"><GraduationCap :size="25" aria-hidden="true" /></span>
          <div>
            <h2>所属班级</h2>
            <p :class="{ 'profile-empty': !profile.className }">{{ profile.className || "暂未填写" }}</p>
          </div>
        </article>
        <article class="profile-fact wide">
          <span class="fact-icon"><Tags :size="22" aria-hidden="true" /></span>
          <div>
            <h2>技术标签</h2>
            <div v-if="profile.skills.length" class="profile-skills">
              <span v-for="skill in profile.skills" :key="skill">{{ skill }}</span>
            </div>
            <p v-else class="profile-empty">暂未添加</p>
          </div>
        </article>
      </section>

      <section v-show="security" id="security-panel" class="settings-grid-list" role="tabpanel" aria-labelledby="security-tab">
        <article class="info-item wide">
          <div>
            <h2><Icon name="lock" :size="17" />{{ profile.demo ? "体验账户" : "登录密码" }}</h2>
            <p>{{ profile.demo ? "注册个人账户后可以设置密码" : "修改密码后需要重新登录" }}</p>
          </div>
          <el-button v-if="profile.demo" type="primary" @click="logout(true)">注册个人账户</el-button>
          <button v-else class="edit-field" aria-label="修改密码" title="修改密码" @click="passwordDialog = true">
            <Icon name="edit" :size="17" />
          </button>
        </article>
        <article class="info-item wide">
          <div>
            <h2><UserRound :size="17" aria-hidden="true" />当前登录账户</h2>
            <p class="profile-value">@{{ profile.username }}</p>
          </div>
          <button type="button" class="settings-logout" :disabled="logoutBusy || uploading" @click="logout()">
            <Icon name="logout" :size="17" />{{ logoutBusy ? "正在退出…" : "退出登录" }}
          </button>
        </article>
      </section>
    </div>

    <el-dialog v-model="passwordDialog" title="修改密码" width="440px" class="settings-dialog"
      destroy-on-close align-center :close-on-click-modal="false" :close-on-press-escape="!passwordBusy"
      :show-close="!passwordBusy" @closed="clearPassword">
      <form @submit.prevent="changePassword">
        <label>原密码
          <el-input v-model="oldPassword" type="password" show-password autocomplete="current-password"
            placeholder="输入当前密码" :disabled="passwordBusy" />
        </label>
        <label>新密码
          <el-input v-model="newPassword" type="password" show-password autocomplete="new-password"
            placeholder="8–64 位密码" :disabled="passwordBusy" />
        </label>
        <label>确认新密码
          <el-input v-model="newConfirmation" type="password" show-password autocomplete="new-password"
            placeholder="再次输入新密码" :disabled="passwordBusy" />
        </label>
        <p v-if="passwordError" class="field-error" role="alert">{{ passwordError }}</p>
        <div class="settings-actions">
          <el-button :disabled="passwordBusy" @click="passwordDialog = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="passwordBusy">修改并重新登录</el-button>
        </div>
      </form>
    </el-dialog>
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
  max-width: 54%;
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
  margin: 0 0 8px;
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
.settings-navigation {
  display: flex;
  align-items: center;
  justify-content: space-between;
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
.avatar-upload {
  display: inline-flex;
  flex: none;
  position: relative;
  padding: 0;
  border: 0;
  background: none;
  border-radius: 50%;
  outline-offset: 4px;
}
.camera-badge {
  position: absolute;
  bottom: 0;
  right: 0;
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  background: var(--blue);
  color: white;
  border-radius: 50%;
  border: 2px solid white;
  box-shadow: 0 2px 8px #274b9e32;
  transition: transform .2s var(--ease-out), background-color .2s;
}
.avatar-upload:is(:hover, :focus-visible) .camera-badge {
  transform: scale(1.1);
  background: var(--navy);
}
.avatar-upload[aria-busy="true"] .camera-badge svg { animation: spin 1s linear infinite; }
.settings-links { display: flex; align-items: center; gap: 12px; }
.settings-home, .profile-edit-link, .settings-logout, .edit-field {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  gap: 7px;
  font-size: 13px;
  font-weight: 500;
  border-radius: 10px;
  white-space: nowrap;
  min-height: 38px;
  padding-inline: 15px;
  transition: color .18s, background-color .18s, border-color .18s, transform .18s;
}
.profile-edit-link {
  color: white;
  background: var(--blue);
  font-weight: 600;
  box-shadow: 0 3px 8px #2856e826;
}
.profile-edit-link:hover { transform: translateY(-1px); background: var(--navy); }
.settings-home {
  color: #395482;
  background: white;
  border: 1px solid #d5dfed;
  box-shadow: var(--surface-shadow);
}
.settings-home span { display: inline-flex; align-items: center; gap: inherit; }
.settings-home .home-symbol { display: none; }
.settings-home svg { transition: transform .18s var(--ease-out); }
.settings-home:hover {
  border-color: #adc5ff;
  background: var(--ice);
}
.settings-home:hover, .settings-tabs button:hover { color: var(--blue); }
.settings-home:hover svg { transform: translateX(-2px); }
.settings-logout {
  border: 1px solid #f2c9cc;
  color: #bf3845;
  background: #fff8f8;
}
.settings-logout:hover { background: #ffefef; border-color: #e99aa3; }
.settings-grid-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-top: 26px;
  animation: reveal .24s var(--ease-out);
}
.settings-grid-list .wide, .profile-editor .wide { grid-column: 1 / -1; }
.profile-story, .profile-fact, .info-item {
  border: 1px solid var(--field-rule);
  border-radius: 16px;
  min-width: 0;
  box-shadow: var(--surface-shadow);
}
.profile-story {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 12px 0 28px;
  background: linear-gradient(110deg, #f8fbff, #f0f6ff 57%, #e4efff);
  border-color: #d6e5fc;
}
.profile-story::before {
  content: "";
  position: absolute;
  z-index: -1;
  inset: 0;
  background: radial-gradient(#83aff854 1px, transparent 1.2px) 0 0 / 13px 13px;
  mask-image: linear-gradient(90deg, transparent 40%, black);
}
.profile-story::after {
  content: "";
  position: absolute;
  inset: auto 0 0;
  height: 5px;
  background: repeating-linear-gradient(-55deg, #91b2f9 0 10px, white 10px 20px, #90dcd9 20px 30px, white 30px 40px);
  opacity: .6;
}
.profile-story > div { min-width: 0; padding: 26px 0 30px; }
.profile-story h2 {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #385b9f;
  font-size: 14px;
  margin-bottom: 11px;
}
.profile-story h2 svg { transform: rotate(180deg); color: #5681e8; stroke: none; }
.profile-story p {
  color: var(--ink);
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 17px;
  line-height: 1.9;
  font-weight: 500;
}
.profile-story .profile-stamp { width: 29%; max-width: 248px; }
.profile-fact {
  display: flex;
  align-items: center;
  gap: 17px;
  padding: 20px 24px;
  min-height: 100px;
}
.profile-fact > div { min-width: 0; overflow-wrap: anywhere; }
.profile-fact h2 { font-size: 13px; font-weight: 500; color: var(--secondary); margin: 0 0 5px; }
.profile-fact p { margin: 0; color: var(--ink); font-size: 17px; font-weight: 600; line-height: 1.5; }
.profile-story .profile-empty, .profile-fact .profile-empty {
  color: var(--muted);
  font-size: 15px;
  font-weight: 400;
}
.fact-icon {
  flex: none;
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  border-radius: 15px;
  color: #345fd5;
  background: linear-gradient(135deg, #edf5ff, #dee9ff);
}
.classroom .fact-icon { color: #087d80; background: linear-gradient(135deg, #e9fcfa, #d6f2ee); }
.wide .fact-icon { color: #7551c6; background: linear-gradient(135deg, #f5f1ff, #ebe3ff); }
.fact-icon svg { stroke-width: 1.75; }
.profile-skills { display: flex; flex-wrap: wrap; gap: 8px; }
.profile-skills span {
  background: #eef4ff;
  color: #325cc8;
  padding: 5px 10px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 500;
}
.profile-skills span:nth-child(3n + 2) { color: #117367; background: #e6f8f4; }
.profile-skills span:nth-child(3n) { color: #704bb5; background: #f3efff; }
.profile-skills span::before { content: "#"; opacity: .65; margin-right: 4px; }
.info-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  min-height: 106px;
  padding: 21px 22px;
  transition: border-color .2s, box-shadow .2s;
}
.info-item > div { min-width: 0; overflow-wrap: anywhere; }
.info-item h2 {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 0 0 9px;
  color: var(--secondary);
  font-weight: 500;
  font-size: 14px;
}
.info-item h2 svg { color: #537bcc; }
.info-item p { margin: 0; font-size: 15px; line-height: 1.65; }
.info-item .profile-value { white-space: pre-wrap; font-weight: 500; font-size: 16px; }
.edit-field {
  width: 38px;
  padding: 0;
  border: 1px solid transparent;
  background: #f2f6ff;
  color: #3e62af;
}
.info-item:has(.edit-field:is(:hover, :focus-visible)) {
  border-color: #bdcefa;
  box-shadow: 0 4px 15px #23489e0b;
}
.edit-field:is(:hover, :focus-visible) { background: #e4edff; color: var(--blue); }
.settings-dialog form, .settings-dialog label { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
.settings-dialog label { gap: 7px; color: var(--ink); }
.settings-dialog .el-input__wrapper { min-height: 42px; }
.settings-dialog .field-error { margin: 0; }
.settings-page.editing .settings-identity { height: clamp(144px, 13vw, 182px); }
.profile-editor {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px;
  padding-top: 30px;
}
.profile-editor .edit-row { display: grid; gap: 9px; grid-template-columns: minmax(0, 1fr); }
.profile-editor label { font-weight: 600; font-size: 15px; }
.profile-editor :is(.el-input__wrapper, .el-select__wrapper) { min-height: 44px; padding-inline: 14px; }
.profile-editor :is(.el-input__inner, .el-textarea__inner, .el-select__input) { font-size: 15px; }
.profile-editor .el-textarea__inner { padding: 12px 14px 24px; line-height: 1.7; }
.profile-editor .el-tag {
  background: #edf3ff;
  border: 0;
  border-radius: 7px;
  color: #325cc8;
  height: 28px;
  font-size: 13px;
}
.profile-editor .el-tag__close { color: #4569bd; }
.profile-editor .el-tag__close:hover { background: var(--blue); color: white; }
.profile-editor .el-select__tags-text { overflow-wrap: anywhere; }
.profile-editor small { color: var(--muted); font-size: 13px; }
.profile-editor .settings-actions { border-top: 1px solid var(--line); padding-top: 20px; margin-top: 0; }
.profile-editor .settings-actions .el-button { min-width: 98px; height: 41px; }
.settings-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 8px;
}
.settings-actions .el-button { min-width: 78px; height: 38px; margin: 0; border-radius: 9px; }
@media (max-width: 1024px) {
  .settings-page { --gutter: 32px; }
  .settings-identity { gap: 18px; }
}
@media (min-width: 621px) and (max-height: 810px) {
  .settings-page { padding-bottom: 20px; }
  .settings-identity { height: clamp(144px, 100dvh - 574px, 188px); }
  .settings-tabs button { height: 58px; }
  .settings-grid-list { margin-top: 20px; gap: 14px; }
  .profile-fact { min-height: 88px; padding-block: 16px; }
  .profile-editor { padding-top: 22px; gap: 18px 24px; }
  .info-item { padding-block: 16px; min-height: 94px; }
}
@media (max-width: 620px) {
  .settings-page { --gutter: 20px; }
  .settings-identity { height: 146px; gap: 14px; }
  .settings-identity .personal-avatar {
    width: 70px !important;
    height: 70px !important;
    font-size: 26px !important;
    border-width: 3px;
  }
  .camera-badge { width: 26px; height: 26px; right: -1px; }
  .camera-badge svg { width: 14px; }
  .settings-name { max-width: 49%; }
  .settings-name h1 { font-size: 22px; margin-bottom: 5px; }
  .settings-name > div { font-size: 12px; }
  .settings-name span:last-child::before { margin-inline: 8px; }
  .settings-tabs { --tabs-gap: 18px; }
  .settings-tabs button { font-size: 15px; height: 60px; gap: 5px; }
  .settings-links { gap: 8px; }
  .settings-links a, .settings-logout { padding-inline: 11px; gap: 5px; }
  .settings-grid-list { grid-template-columns: minmax(0, 1fr); gap: 12px; margin-top: 18px; }
  .info-item { min-height: 90px; gap: 12px; padding: 15px 16px; }
  .info-item h2 { font-size: 13px; margin-bottom: 6px; }
  .profile-story { padding: 0 0 0 17px; gap: 0; min-height: 134px; }
  .profile-story > div { padding: 19px 0 23px; }
  .profile-story h2 { margin-bottom: 7px; }
  .profile-story p { font-size: 15px; line-height: 1.75; }
  .profile-story .profile-stamp { width: 34%; }
  .profile-fact { min-height: 82px; gap: 13px; padding: 14px 16px; }
  .profile-fact p { font-size: 16px; }
  .fact-icon { width: 40px; height: 40px; border-radius: 13px; }
  .profile-editor { grid-template-columns: minmax(0, 1fr); gap: 18px; padding-top: 20px; }
  .profile-editor .settings-actions { padding-top: 16px; }
  .profile-editor .settings-actions .el-button { flex: 1; }
  .edit-field { width: 40px; height: 40px; }
  :is(.profile-editor, .settings-dialog) :is(.el-input__inner, .el-textarea__inner, .el-select__input) { font-size: 16px; }
}
@media (max-width: 480px) {
  .settings-links:has(.profile-edit-link) .settings-home { width: 38px; padding: 0; }
  .settings-links:has(.profile-edit-link) .settings-home span { display: none; }
  .settings-links:has(.profile-edit-link) .home-symbol { display: block; }
}
@media (max-width: 380px) {
  .settings-page { --gutter: 16px; }
  .settings-name { max-width: calc(100% - 168px); }
  .settings-tabs button > svg { display: none; }
  .settings-tabs { --tabs-gap: 14px; }
}
</style>

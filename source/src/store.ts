import { reactive } from "vue";
import type { Profile } from "./services/accounts";
import type {
  Role,
  Problem,
  Exam,
  ExamUsage,
  Submission,
  ClassRoom,
  ApiKey,
  Audit,
} from "./types";
export interface State {
  profile: Profile | null;
  contentVersion: number;
  role: Role;
  name: string;
  loggedIn: boolean;
  problems: Problem[];
  exams: Exam[];
  submissions: Submission[];
  classes: ClassRoom[];
  keys: ApiKey[];
  audits: Audit[];
  aiUsage: Record<string, ExamUsage>;
  banks: string[];
  users: { id: string; name: string; role: Role; enabled: boolean }[];
}
export const state = reactive<State>({
  profile: null, contentVersion: 2, role: "student", name: "", loggedIn: false,
  problems: [], exams: [], submissions: [], classes: [], keys: [], audits: [],
  aiUsage: {}, banks: [], users: [],
});
export function applyAccount(profile: Profile | null) {
  state.profile = profile;
  state.loggedIn = !!profile;
  if (profile) {
    state.name = profile.nickname;
    state.role = profile.role;
  }
}
export const userId = () => state.profile?.id || `u-${state.role}`;
export function audit(action: string, reason: string) {
  state.audits.unshift({
    id: crypto.randomUUID(),
    action,
    reason,
    time: new Date().toISOString(),
    actor:
      state.role === "teacher"
        ? "陈老师"
        : state.role === "admin"
          ? "管理员"
          : state.name,
  });
}

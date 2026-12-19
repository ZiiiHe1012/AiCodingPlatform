import type { RouteLocationNormalized } from "vue-router";
import type { Profile } from "./accounts";
import { request, type api } from "./api";
import type { state } from "../store";
import type { AssessmentReport } from "./contracts";

import type { Draft, ExamUsage, ProjectFiles } from "../types";

export interface WorkspaceInfo {
  runner_status: "on_demand" | "closed" | "ready" | "unavailable" | "preparing"; runner_note: string;
  id: string; problem_id: string; version: number; preview_available: boolean; stack: string; model: string;
}
interface BrowserTask {
  files: ProjectFiles; runtime: "python" | "node"; command: string; allow_online: boolean;
}
async function executeBrowserTask(task: BrowserTask, signal: AbortSignal) {
  if (task.runtime === "python") {
    const { runBrowserPython } = await import("../browser/python");
    return runBrowserPython(task.files, task.command, signal);
  }
  const { runJavaScript } = await import("../browser/javascript");
  return runJavaScript(task.files, task.command, signal, task.allow_online);
}
export interface JobProgress {
  id: string; status: string; events: {at:string; event:string; detail:string}[];
}
type UpdateJob = (job: JobProgress) => void;

interface PlatformClient {
  readonly examReadOnly: boolean;
  readonly serverNow: number;
  readonly draft: Draft | null;
  answerSummary(id: string): Promise<{
    items: { id: string; title: string; answered: boolean; missing: string[] }[];
    versions: Record<string, number>;
  }>;
  workspace(scope:string, pid:string): Promise<WorkspaceInfo>;
  versions(key:string): Promise<{version:number; updatedAt:string}[]>;
  restoreDraft(key:string, version:number, expected:number): Promise<Draft>;
  restartDraft(key:string, problemVersion:string, versions:Record<string, number>, wholeExam:boolean):
    Promise<{versions:Record<string, number>}>;
  runCommand(pid:string, files:ProjectFiles, command:string, update:UpdateJob): Promise<{message:string}>;
  fullCheck(pid:string, files:ProjectFiles, update:UpdateJob): Promise<{message:string}>;
  askProject(pid:string, files:ProjectFiles, message:string, file:string, update:UpdateJob, analysisOnly?:boolean):
    Promise<{text:string; changes?:ProjectFiles; suggestion:string; file:string; tokens:number}>;
  cancelJob(id:string): Promise<unknown>;
  usage(scope:string): Promise<ExamUsage>;
  readonly live: boolean;
  report(id: string): Promise<AssessmentReport>;
  route(to: RouteLocationNormalized, local: Profile | null): Promise<Profile | null>;
  logout(): Promise<void>;
  changePassword(oldPassword: string, newPassword: string): Promise<void>;
  updateProfile(data: Pick<Profile, "nickname" | "bio" | "className" | "avatar" | "skills">): Promise<Profile>;
}

export let platform: PlatformClient | undefined;

export async function connectPlatform(services: typeof api, store: typeof state) {
  const url = "/assets/codelab-backend.js";
  const { connectBackend } = await import(/* @vite-ignore */ url);
  platform = connectBackend(services, store, request, executeBrowserTask);
}

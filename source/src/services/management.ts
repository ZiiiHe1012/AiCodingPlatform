import { ElMessage } from "element-plus";
import { request } from "./api";

export async function allPages<T>(path: string): Promise<T[]> {
  const items: T[] = [];
  const separator = path.includes("?") ? "&" : "?";
  for (let page = 1; ; page++) {
    const result = await request<{ items: T[]; total: number }>(
      "GET", path + separator + "page=" + page + "&page_size=100",
    );
    items.push(...result.items);
    if (!result.items.length || items.length >= result.total) return items;
  }
}

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : "请求失败，请重试";
}

export function showError(error: unknown) {
  if (error === "cancel" || error === "close") return;
  ElMessage.error(errorText(error));
}

export interface FinalSubmission {
  id: string;
  problemId: string;
  title?: string | null;
  status: string;
  version: number;
  scores: number[] | null;
}

export interface GradeRow {
  user_id: string;
  nickname: string;
  dimensions: number[] | null;
  score: number | null;
  status: string;
  submissions: FinalSubmission[];
}

export interface ProcessRecord {
  id: string;
  kind: "grade" | "run" | "ai" | "full_check";
  status: string;
  problem_id: string;
  user_id: string;
  submission_id: string | null;
  events: { at: string; event: string; detail: string }[];
}

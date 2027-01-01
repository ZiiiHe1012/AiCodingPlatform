/** 后端接入契约。所有路径统一加 /api/v1 前缀；实现只在服务端。 */
import { request } from "./api";
import type { ClassRoom, Exam, SubmissionStatus } from "../types";

export interface AssessmentReport {
  submission_id: string;
  report_status: "pending" | "completed";
  status: SubmissionStatus;
  grade_version: number;
  score_visible?: boolean;
  has_solution?: boolean;
  can_practice?: boolean;
  exam_result?: { score: number; weight: number; answered: number; total: number } | null;
  grading_method?: "hybrid" | "ai_static" | "objective" | "manual" | null;
  grading_note?: string | null;
  model?: string | null;
  ai_points?: number | null;
  ai_points_possible?: number | null;
  score: number | null;
  dimensions: {
    id: string;
    score: number;
    weight: number;
    suggestion?: string;
    criteria?: { id: string; name: string; score: number; weight: number }[];
    evidence: { criterion?: string; source?: "explanation"; file?: string; line?: number; quote?: string; description: string }[];
  }[];
  scoring_version: string;
  provenance?: { code_sha256: string; problem_version: string; test_version: string; prompt_version: string; rubric_version: string } | null;
  published_at: string | null;
  review_deadline: string | null;
}
export const backend = {
  classes: {
    list: () => request<ClassRoom[]>("GET", "/classes"),
    create: (name: string) => request<ClassRoom>("POST", "/classes", { name }),
    joinPreview: (code: string) =>
      request<{ class_name: string; teacher_nickname: string }>(
        "POST",
        "/classes/invitations/preview",
        { code },
      ),
    join: (code: string) => request<ClassRoom>("POST", "/classes/join", { code }),
    update: (id: string, data: Partial<ClassRoom>) =>
      request("PATCH", `/classes/${id}`, data),
    resetCode: (id: string) =>
      request("POST", `/classes/${id}/invitation/reset`),
    importMembers: (id: string, members: string[]) =>
      request<{imported:number; duplicates:number; errors:{line:number;message:string}[]}>("POST", `/classes/${id}/members/import`, { members }),
    removeMember: (id: string, userId: string) =>
      request("DELETE", `/classes/${id}/members/${userId}`),
  },
  exams: {
    detail: (id: string) => request<Exam>("GET", `/exams/${id}?view=summary`),
    publish: (id: string) => request("POST", `/exams/${id}/publish?view=summary`),
    cancel: (id: string, reason: string) =>
      request("POST", `/exams/${id}/cancel?view=summary`, { reason }),
  },
};

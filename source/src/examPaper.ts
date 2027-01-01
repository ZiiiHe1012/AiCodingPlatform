import { ElMessageBox } from "element-plus";
import { weightedScore } from "./domain";
import { sameFiles, upgradeDraft } from "./project";
import { api, isMock, request } from "./services/api";
import { platform } from "./services/platform";
import { state, userId } from "./store";
import type { Draft, Exam, Submission } from "./types";

function mockAnswers(paper: Exam) {
  const drafts: Record<string, Draft> = {};
  for (const id of paper.problemIds) {
    try {
      const saved = localStorage.getItem("codelab-draft-" + userId() + ":" + paper.id + ":" + id);
      if (saved) drafts[id] = upgradeDraft(JSON.parse(saved));
    } catch { /* Ignore an incomplete browser write. */ }
  }
  return drafts;
}

export interface AnswerState {
  answered: boolean;
  missing?: string[];
  submission?: Submission;
  points?: number;
}

export async function paperResults(paper: Exam) {
  const answers: Record<string, AnswerState> = {};
  let total: number | undefined;
  if (!paper.receipt) {
    if (platform?.live) {
      const summary = await platform.answerSummary(paper.id);
      for (const item of summary.items) answers[item.id] = item;
    } else {
      const drafts = mockAnswers(paper);
      for (const p of paper.snapshots || []) {
        const d = drafts[p.id];
        answers[p.id] = { answered: !!d && (!sameFiles(p.files, d.files) || !!d.explanation.trim()) };
      }
    }
    return { answers, total };
  }

  const submissions = isMock ? state.submissions : await request<Submission[]>("GET", "/submissions?view=summary&exam=" + encodeURIComponent(paper.id));
  const finals = submissions.filter(s => s.examId === paper.id && s.userId === userId() && s.kind === "final");
  for (const [i, id] of paper.problemIds.entries()) {
    const submission = finals.find(s => s.problemId === id);
    const answer: AnswerState = { answered: !!submission, submission };
    if (paper.published && submission?.scores && submission.status === "COMPLETED") {
      answer.points = weightedScore(submission.scores, submission.problemSnapshot?.weights) * paper.weights[i] / 100;
    }
    answers[id] = answer;
  }
  if (paper.published) {
    // Use the official total to avoid accumulating rounding differences across questions.
    if (!finals.length) total = 0;
    else if (platform?.live && finals.every(s => s.status === "COMPLETED"))
      total = (await platform.report(finals[0].id)).exam_result?.score;
  }
  return { answers, total };
}

export async function handInPaper(paper: Exam, auto: boolean, onMissing?: () => void) {
  let versions: Record<string, number> | undefined;
  if (!auto) {
    let message = "交卷后无法继续修改。";
    if (platform?.live) {
      // Confirm the same saved versions that the server will collect, even after a long stay on the overview.
      const summary = await platform.answerSummary(paper.id);
      const missing = summary.items.filter(item => item.missing.length);
      if (missing.length) {
        onMissing?.();
        await ElMessageBox.alert(missing.map(item => item.title + " · " + item.missing.join("、")).join("\n"),
          "请补全验证说明", { confirmButtonText: "继续作答" }).catch(() => {});
        return;
      }
      versions = summary.versions;
      const blank = summary.items.flatMap((item, i) => item.answered ? [] : [i + 1]);
      message = "已作答 " + (summary.items.length - blank.length) + " / " + summary.items.length
        + (blank.length ? "，第 " + blank.join("、") + " 题未作答。" : "。") + message;
    }
    try {
      await ElMessageBox.confirm(message, "确认交卷", {
        confirmButtonText: "确认交卷", cancelButtonText: "继续作答", type: "warning",
      });
    } catch { return; }
  }
  return api.handIn(paper.id, isMock ? mockAnswers(paper) : {}, auto ? { auto: true } : { versions });
}

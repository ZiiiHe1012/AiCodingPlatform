import { userId } from "./store";

export function workspacePath(pid: string, exam?: string) {
  return "/workspace/" + encodeURIComponent(pid) + (exam ? "?" + new URLSearchParams({ exam }) : "");
}

export function examOverviewPath(exam: string) {
  return "/workspace/exam/" + encodeURIComponent(exam);
}

export function openWorkspaceWindow(pid: string, event?: MouseEvent) {
  if (event && (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)) return;
  event?.preventDefault();
  openWindow(workspacePath(pid), pid);
}

export function openExamWindow(exam: string) {
  openWindow(examOverviewPath(exam), "", exam);
}

function openWindow(path: string, pid: string, exam?: string) {
  const name = "codelab-workspace-" + encodeURIComponent([userId(), exam || "practice", pid].join(":"));
  const child = window.open("", name, `popup=yes,width=${screen.availWidth},height=${screen.availHeight},resizable=yes,scrollbars=yes`);
  if (!child) {
    location.assign(path);
    return;
  }
  // A second click should focus the active exam, including its current question.
  try {
    const current = new URL(child.location.href);
    const inExam = exam && current.pathname.startsWith("/workspace/") && current.searchParams.get("exam") === exam;
    if (current.origin !== location.origin || (current.pathname !== path && !inExam))
      child.location.replace(path);
    child.focus();
  } catch {
    location.assign(path);
  }
}

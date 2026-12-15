import { userId } from "./store";

export function workspacePath(pid: string, exam?: string) {
  return "/workspace/" + encodeURIComponent(pid) + (exam ? "?" + new URLSearchParams({ exam }) : "");
}

export function openWorkspaceWindow(pid: string, exam?: string, event?: MouseEvent) {
  if (event && (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)) return;
  event?.preventDefault();
  const path = workspacePath(pid, exam);
  const name = "codelab-workspace-" + encodeURIComponent([userId(), exam || "practice", exam ? "" : pid].join(":"));
  const child = window.open("", name, `popup=yes,width=${screen.availWidth},height=${screen.availHeight},resizable=yes,scrollbars=yes`);
  if (!child) {
    location.assign(path);
    return;
  }
  // A second click should focus the active exam, including its current question.
  try {
    const current = new URL(child.location.href);
    if (current.origin !== location.origin || !current.pathname.startsWith("/workspace/") ||
        (exam ? current.searchParams.get("exam") !== exam : current.pathname !== path))
      child.location.replace(path);
    child.focus();
  } catch {
    location.assign(path);
  }
}

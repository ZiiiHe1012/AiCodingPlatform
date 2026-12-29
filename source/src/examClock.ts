import { isMock } from "./services/api";
import { platform } from "./services/platform";

export function examNow(examId?: string) {
  if (isMock && examId === "exam-1") {
    const k = "codelab-demo-clock";
    let origin = Number(sessionStorage.getItem(k));
    if (!origin) {
      origin = Date.now();
      sessionStorage.setItem(k, String(origin));
    }
    return Date.parse("2026-10-31T14:29:00+08:00") + Date.now() - origin;
  }
  return platform?.serverNow ?? Date.now();
}

export function secondsLeft(end: string, now: number) {
  return Math.max(0, Math.ceil((Date.parse(end) - now) / 1000));
}

export function formatCountdown(seconds: number) {
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map(v => String(v).padStart(2, "0")).join(":");
}

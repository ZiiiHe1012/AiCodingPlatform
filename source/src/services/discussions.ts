import { onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { request } from "./api";

export const categories = ["题目答疑", "经验分享", "考试复盘", "考试通知"] as const;
export type Category = typeof categories[number];
interface Access {
  roomName: string;
  manager: boolean;
  archived: boolean;
  restricted: boolean;
  serverTime: string;
  nextChange: string | null;
}
interface Post {
  id: string;
  author: string;
  teacher: boolean;
  mine: boolean;
  created: string;
}
interface Topic extends Post {
  title: string;
  category: Category;
  problemId: string | null;
  examId: string | null;
  pinned: boolean;
  closed: boolean;
  acceptedId: string | null;
}
export interface Reply extends Post {
  parentId: string | null;
  content: string;
  endorsed: boolean;
}
export interface Discussion extends Access, Topic {
  content: string;
  problemTitle: string | null;
  examTitle: string | null;
  replies: Reply[];
}
export interface Board extends Access {
  items: (Topic & { preview: string; replyCount: number })[];
  problems: { id: string; title: string }[];
}
export const discussionPath = (room: string) => "/classes/" + encodeURIComponent(room) + "/discussions";
export function boardLink(room: string, problem?: string, exam?: string) {
  return { path: "/classes", query: { room, tab: "discussion", problem, exam } };
}

// Recheck on return to the tab, at a scheduled exam boundary and for newly published exams.
export function useDiscussion<T extends Access>(path: string) {
  const data = shallowRef<T>();
  const error = ref("");
  let timer = 0, version = 0;
  async function load() {
    const current = ++version;
    window.clearTimeout(timer);
    try {
      const result = await request<T>("GET", path);
      if (current !== version) return;
      error.value = "";
      data.value = result;
      const change = result.nextChange ? Date.parse(result.nextChange) - Date.parse(result.serverTime) : Infinity;
      timer = window.setTimeout(() => {
        if (change <= 60000) data.value = undefined;
        void load();
      }, Math.min(60000, change + 50));
    } catch (e) {
      if (current !== version) return;
      data.value = undefined;
      error.value = (e as Error).message;
    }
  }
  onMounted(() => {
    void load();
    window.addEventListener("focus", load);
  });
  onBeforeUnmount(() => {
    version++;
    window.clearTimeout(timer);
    window.removeEventListener("focus", load);
  });
  return { data, error, load };
}

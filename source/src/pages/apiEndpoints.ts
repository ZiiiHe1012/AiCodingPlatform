import { baseURL } from "../services/api";

export const apiRoot = new URL(baseURL, location.origin).href.replace(/\/$/, "");

export const endpoints = [
  { id: "problems", method: "GET", path: "/problems", title: "查询题目列表", scope: "problems:read" },
  { id: "problem", method: "GET", path: "/problems/{id}", title: "获取题目工程", scope: "problems:read" },
  { id: "submit", method: "POST", path: "/submissions", title: "提交个人练习", scope: "submissions:write" },
  { id: "submissions", method: "GET", path: "/submissions", title: "查看提交列表", scope: "submissions:read" },
  { id: "submission", method: "GET", path: "/submissions/{id}", title: "查询提交状态", scope: "submissions:read" },
  { id: "report", method: "GET", path: "/submissions/{id}/report", title: "获取评分报告", scope: "reports:read" },
] as const;

export const taskTypes = [
  "需求实现",
  "代码理解",
  "缺陷修复",
  "工程重构",
] as const;
export const stacks = [
  "Vue 3 / TypeScript",
  "Node.js / TypeScript",
  "Python 3.12 / pytest",
];

export const aiStrengthLabels = {
  low: "低档 · 建设性建议",
  medium: "中档 · 详细指导",
  high: "高档 · 自主改码",
} as const;

export const dimensionNames = [
  "需求达成",
  "健壮性与安全",
  "代码质量",
  "工程设计",
  "验证与测试",
  "分析与 AI 协作",
];
export const defaultWeights = [40, 15, 15, 10, 10, 10];
export function weightedScore(scores: number[], weights = defaultWeights) {
  if (
    scores.length !== 6 ||
    weights.length !== 6 ||
    weights.some((w) => !Number.isFinite(w) || w < 0) ||
    Math.abs(weights.reduce((a, b) => a + b, 0) - 100) > 1e-8 ||
    scores.some((s) => !Number.isFinite(s) || s < 0 || s > 100)
  )
    throw new Error("六维分值须为 0–100，权重之和须为 100%");
  return scores.reduce((s, v, i) => s + (v * weights[i]) / 100, 0);
}
export function validateWeights(weights: number[]) {
  return (
    weights.length > 0 &&
    weights.every((w) => Number.isFinite(w) && w > 0) &&
    Math.abs(weights.reduce((a, b) => a + b, 0) - 100) < 1e-8
  );
}
export function canUseAI(
  requests: number,
  tokens: number,
  requestLimit = 30,
  tokenLimit = 30000,
) {
  return (requestLimit === 0 || requests < requestLimit) &&
    (tokenLimit === 0 || tokens < tokenLimit);
}
export function formatAIQuota(requests: number, tokens: number) {
  const calls = requests === 0 ? "调用次数无上限" : `${requests.toLocaleString()} 次`;
  const budget = tokens === 0 ? "Token无上限" : `${tokens.toLocaleString()} Token`;
  return `${calls} · ${budget}`;
}
export function validatePackagePath(path: string) {
  return (
    !/(^[\\/]|^[a-z]:|(^|[\\/])\.\.([\\/]|$))/i.test(path) &&
    !/\.(exe|dll|sh|bat|cmd|ps1|msi)$/i.test(path)
  );
}
const shortTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hour12: false,
});
const fullTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hour12: false,
});

export function formatTime(value: string) {
  return shortTime.format(new Date(value));
}

export function formatFullTime(value: string) {
  return fullTime.format(new Date(value));
}

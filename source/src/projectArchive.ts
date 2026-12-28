import { zipSync, strToU8 } from "fflate";
import type { ProjectFiles } from "./types";

export function downloadProject(
  name: string,
  files: ProjectFiles,
  explanation = "",
  aiHistory: { role: string; text: string }[] = [],
) {
  const content = {
    ...files,
    ...(explanation ? { "DELIVERY.md": explanation } : {}),
    ...(aiHistory.length
      ? {
          "AI_COLLABORATION.md": aiHistory
            .map(
              (m) =>
                `## ${m.role === "user" ? "提问" : "AI 回复"}\n\n${m.text}`,
            )
            .join("\n\n"),
        }
      : {}),
  };
  const zip = zipSync(
    Object.fromEntries(
      Object.entries(content).map(([path, text]) => [path, strToU8(text)]),
    ),
  );
  const url = URL.createObjectURL(
    new Blob([new Uint8Array(zip)], { type: "application/zip" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = name + ".zip";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

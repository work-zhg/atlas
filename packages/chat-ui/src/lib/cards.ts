import { chartOf } from "./chart";
import type { ChartSnapshot, TaskDraft, TaskNotice } from "./events";
import type { ToolCall } from "./run-reducer";

export type ToolCard =
  | { kind: "chart"; chart: ChartSnapshot }
  | { kind: "taskNotice"; notice: TaskNotice }
  | { kind: "taskDraft"; draft: TaskDraft };

export function cardOf(call: ToolCall): ToolCard | null {
  const chart = chartOf(call);
  if (chart) return { kind: "chart", chart };
  if (call.status !== "ok") return null;
  const { notice, task_draft: draft } = call.artifact ?? {};
  if (notice) return { kind: "taskNotice", notice };
  return draft ? { kind: "taskDraft", draft } : null;
}

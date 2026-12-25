import type { Thread } from "@/api/types";

export interface ThreadBadge {
  label: string;
  color: string;
  needsMe: boolean;
  active: boolean;
  live: boolean;
}

export function threadBadge(thread: Pick<Thread, "last_run">): ThreadBadge | null {
  const run = thread.last_run;
  if (!run) return null;
  if (run.needs_approval) {
    return { label: "待审批", color: "warning", needsMe: true, active: true, live: false };
  }
  switch (run.status) {
    case "queued":
    case "running":
      return { label: "运行中", color: "success", needsMe: false, active: true, live: true };
    case "suspended":
      return {
        label: run.waiting.includes("subagent") ? "等待子智能体" : "已挂起",
        color: "processing",
        needsMe: false,
        active: true,
        live: true,
      };
    case "failed":
    case "interrupted":
      return { label: "失败", color: "error", needsMe: false, active: false, live: false };
    default:
      return null;
  }
}

export function appName(code: string): string {
  return ({ teamflow: "TeamFlow", bench: "评测" } as Record<string, string>)[code] ?? code;
}

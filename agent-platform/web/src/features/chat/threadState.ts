import { t } from "@/i18n";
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
    return { label: t("threadState.waitingApproval"), color: "warning", needsMe: true, active: true, live: false };
  }
  switch (run.status) {
    case "queued":
    case "running":
      return { label: t("common.running"), color: "success", needsMe: false, active: true, live: true };
    case "suspended":
      return {
        label: run.waiting.includes("subagent") ? t("threadState.waitingSubAgents") : t("threadState.suspended"),
        color: "processing",
        needsMe: false,
        active: true,
        live: true,
      };
    case "failed":
    case "interrupted":
      return { label: t("common.failed"), color: "error", needsMe: false, active: false, live: false };
    default:
      return null;
  }
}

export function appName(code: string): string {
  return ({ teamflow: "TeamFlow", bench: t("threadState.eval") } as Record<string, string>)[code] ?? code;
}

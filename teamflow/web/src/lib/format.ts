import { t } from "@/i18n";
import type { Level, MarketTemplate, NodeStatus, ProcessStatus, ReviewRule } from "./types";

export const LEVEL: Record<Level, { label: string; color: string; hint: string }> = {
  OWNER: { label: t("level.owner"), color: "purple", hint: t("level.ownerNote") },
  WRITE: { label: t("common.readWrite"), color: "blue", hint: t("level.writeNote") },
  READ: { label: t("common.readOnly"), color: "default", hint: t("level.readNote") },
  NONE: { label: t("common.none"), color: "default", hint: "" },
};

export const levelOptions = <L extends Level>(levels: L[]) =>
  levels.map((l) => ({
    value: l,
    label: LEVEL[l].label,
    desc: LEVEL[l].hint,
  }));

export const NODE_STATUS: Record<NodeStatus, { label: string; color: string; bg: string; hint?: string }> = {
  pending: { label: t("status.notStarted"), color: "#64748b", bg: "#f1f5f9" },
  working: { label: t("common.inProgress"), color: "#1d4ed8", bg: "#e0ecff" },
  exit_review: { label: t("status.exitReview"), color: "#b45309", bg: "#fef3e2" },
  exited: { label: t("event.exited"), color: "#0f766e", bg: "#ddf7f2", hint: t("status.exitReviewNote") },
  admit_review: { label: t("status.admitReview"), color: "#7e22ce", bg: "#f5edff", hint: t("status.admitReviewNote") },
  passed: { label: t("common.completed"), color: "#15803d", bg: "#e3f7e8" },
  returned: { label: t("status.returned"), color: "#b91c1c", bg: "#fdeaea", hint: t("status.returnedNote") },
};

export const PROCESS_STATUS: Record<ProcessStatus, { label: string; color: string }> = {
  running: { label: t("common.inProgress"), color: "processing" },
  completed: { label: t("common.completed"), color: "success" },
  terminated: { label: t("flow.isTerminated"), color: "default" },
};

export const MARKET_STATUS: Record<MarketTemplate["status"], [string, string]> = {
  listed: [t("market.published"), "success"],
  unlisted: [t("market.unpublished"), "default"],
  draft: [t("template.notPublished"), "warning"],
};

export const RULE: Record<ReviewRule, string> = { any: t("rule.any"), all: t("rule.all") };
export const STAGE = { admit: t("stage.admit"), exit: t("stage.exit") } as const;
export const STAGE_INLINE = { admit: t("stage.admitInline"), exit: t("stage.exitInline") } as const;

export function dt(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return t("common.justNow");
  if (s < 3600) return t("time.minutesAgo", { count: Math.floor(s / 60) });
  if (s < 86400) return t("time.hoursAgo", { count: Math.floor(s / 3600) });
  if (s < 86400 * 2) return t("common.yesterday");
  return dt(iso);
}

export function since(iso: string | null | undefined): string {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 86400 * 2) return ago(iso);
  if (s < 86400 * 30) return t("time.daysAgo", { count: Math.floor(s / 86400) });
  if (s < 86400 * 365) return t("time.monthsAgo", { count: Math.floor(s / (86400 * 30)) });
  return t("time.yearsAgo", { count: Math.floor(s / (86400 * 365)) });
}

export function size(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const base = (p: string) => p.replace(/\/$/, "").split("/").pop() ?? p;

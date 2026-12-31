import { thinkingDuration } from "@atlas/chat-ui/src/lib/format";

import type { ScheduledTask, TaskFire } from "@/api/scheduled-tasks";
import { t } from "@/i18n";

interface State {
  label: string;
  color?: string;
}

const STATUS: Record<TaskFire["status"], State> = {
  pending: { label: t("fire.pending") },
  running: { label: t("common.running"), color: "processing" },
  waiting: { label: t("fire.waiting"), color: "warning" },
  done: { label: t("fire.quiet") },
  failed: { label: t("common.failed"), color: "error" },
  not_started: { label: t("fire.notStarted"), color: "error" },
  skipped: { label: t("fire.skipped") },
  cancelled: { label: t("common.canceled") },
};

const REASON: Record<NonNullable<TaskFire["reason"]>, string> = {
  busy: t("fireReason.busy"),
  waiting: t("fireReason.waiting"),
  no_access: t("fireReason.noAccess"),
  device_offline: t("fireReason.deviceOffline"),
  agent_gone: t("fireReason.agentGone"),
  device_gone: t("fireReason.deviceGone"),
  bad_settings: t("fireReason.badSettings"),
  system_busy: t("fireReason.systemBusy"),
  run_failed: t("fireReason.runFailed"),
};

const PAUSED: Record<NonNullable<ScheduledTask["paused_because"]>, string | null> = {
  owner: null,
  once_done: t("paused.onceDone"),
  agent_gone: t("fireReason.agentGone"),
  device_gone: t("fireReason.deviceGone"),
};

export function fireState(fire: TaskFire): State {
  if (fire.status === "done" && fire.notified > 0) return { label: t("fire.notified", { count: fire.notified }), color: "success" };
  return STATUS[fire.status];
}

export function fireText(fire: TaskFire): string {
  return fire.said ?? (fire.reason ? REASON[fire.reason] : "");
}

export function triggerText(fire: TaskFire): string {
  if (fire.trigger === "manual") return t("task.byHand");
  return fire.merged > 0 ? t("task.merged", { count: fire.merged }) : "";
}

export function spent(seconds: number | null): string {
  if (seconds === null) return "—";
  return thinkingDuration(seconds * 1000);
}

export function pausedText(task: ScheduledTask): string | null {
  return task.paused_because ? PAUSED[task.paused_because] : null;
}

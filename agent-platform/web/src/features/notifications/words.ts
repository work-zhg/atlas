import type { Notification, NotificationKind } from "@/api/notifications";
import { t } from "@/i18n";

type Delivery = Notification["deliveries"][number];

export const KIND: Record<NotificationKind, { label: string; color?: string }> = {
  result: { label: t("notify.result"), color: "blue" },
  waiting: { label: t("fire.waiting"), color: "warning" },
  failed: { label: t("common.failed"), color: "error" },
  paused: { label: t("task.paused") },
};

const STATUS: Record<Delivery["status"], string> = {
  pending: t("notify.sending"),
  accepted: t("notify.accepted"),
  delivered: t("notify.delivered"),
  failed: t("notify.failed"),
  skipped: t("notify.skipped"),
  merged: t("notify.merged"),
};

const REASON: Record<NonNullable<Delivery["reason"]>, string> = {
  quiet: t("notify.quiet"),
  no_bot: t("notify.noBot"),
  refused: t("notify.refused"),
  undelivered: t("notify.undelivered"),
  seen: t("notify.seen"),
  expired: t("notify.expired"),
};

export function deliveryText(delivery: Delivery): string {
  const { status, reason, problem } = delivery;
  if (status === "pending" && reason === "quiet") return REASON.quiet;
  const why = problem || (reason && REASON[reason]);
  return why ? t("notify.because", { status: STATUS[status], reason: why }) : STATUS[status];
}

export function hrefOf(notification: Notification): string {
  return notification.link ?? `/chat/${notification.thread_id}`;
}

export function headline(notification: Notification): string {
  return notification.items.map((one) => one.title).join(t("common.listSeparator"));
}

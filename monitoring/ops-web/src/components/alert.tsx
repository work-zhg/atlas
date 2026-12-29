import { opsUrl } from "@atlas/ops-ui";
import { Tag } from "antd";

import { t } from "@/i18n";
import type { Alert } from "@/lib/monitoring";

export const KIND: Record<Alert["kind"], string> = { business: t("rule.business"), base: t("channel.systemAlerts") };

export function AlertTag({ alert }: { alert: Alert }) {
  if (alert.ended_at) return <Tag color="success">{t("alert.resolved")}</Tag>;
  if (alert.silence) return <Tag>{t("silence.done")}</Tag>;
  return <Tag color="error">{t("rule.firing")}</Tag>;
}

export const logsUrl = (a: Alert) => (a.service ? opsUrl("logquery", `/search?service=${encodeURIComponent(a.service)}`) : null);

export function lasted(a: Alert): string {
  const minutes = Math.floor(((a.ended_at ? Date.parse(a.ended_at) : Date.now()) - Date.parse(a.started_at)) / 60_000);
  if (minutes < 1) return t("time.underMinute");
  if (minutes < 60) return t("time.minutesOnly", { minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t("time.hoursMinutes", { hours, minutes: minutes % 60 });
  return t("time.daysHours", { days: Math.floor(hours / 24), hours: hours % 24 });
}

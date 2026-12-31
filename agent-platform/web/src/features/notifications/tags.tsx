"use client";

import { Tag } from "antd";

import type { Notification } from "@/api/notifications";
import { t } from "@/i18n";

import { KIND } from "./words";

export function NotificationTag({ notification }: { notification: Notification }) {
  const { label, color } = KIND[notification.kind];
  return <Tag color={notification.settled_at ? undefined : color}>{label}</Tag>;
}

export function NotificationState({ notification: { settled_at, kind, read } }: { notification: Notification }) {
  if (settled_at) return <>{kind === "waiting" ? t("notify.handled") : t("notify.recovered")}</>;
  return <>{read ? t("notify.read") : t("notify.unread")}</>;
}

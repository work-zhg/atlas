"use client";

import { type Notification, useChannels } from "@/api/notifications";
import { t } from "@/i18n";

import styles from "./notifications.module.css";
import { deliveryText } from "./words";

export function Delivered({ notification }: { notification: Notification }) {
  const { nameOf } = useChannels();
  return (
    <div className={styles.delivered}>
      <span>{t("notify.on", { channel: t("task.inApp"), state: t("notify.delivered") })}</span>
      {notification.deliveries.map((one) => (
        <span key={one.channel} data-failed={one.status === "failed" ? 1 : undefined}>
          {t("notify.on", { channel: nameOf(one.channel), state: deliveryText(one) })}
        </span>
      ))}
    </div>
  );
}

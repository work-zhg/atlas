"use client";

import type { NotificationSettingsIn, NotificationSettingsOut } from "@atlas/api-types/agent";
import { EmptyState, ErrorBox, errorText } from "@atlas/ui";
import { App, Button, Card, Checkbox, Skeleton, Switch, Tag, TimePicker } from "antd";
import dayjs from "dayjs";
import type { ReactNode } from "react";

import { useChannels, useNotificationSettings, useSaveNotificationSettings } from "@/api/notifications";
import { t } from "@/i18n";
import { MESSAGE_UI_BASE } from "@/lib/http";

import styles from "./notifications.module.css";

type Change = (part: Partial<NotificationSettingsIn>) => void;

const CLOCK = "HH:mm";
const NIGHT = { start: "22:00", end: "08:00" };

const REMINDERS = [
  { key: "waiting", name: t("reminder.pending"), about: t("reminder.pendingHint") },
  { key: "ended", name: t("reminder.finished"), about: t("reminder.finishedHint") },
] as const;

function Row({ name, about, children }: { name: ReactNode; about?: ReactNode; children: ReactNode }) {
  return (
    <div className={styles.channel}>
      <div>
        <b>{name}</b>
        {about && <div className={styles.faint}>{about}</div>}
      </div>
      {children}
    </div>
  );
}

function Channels({ onChange }: { onChange: Change }) {
  const { all, defaults, ready, failed } = useChannels();
  if (!ready) return <Skeleton active title={false} paragraph={{ rows: 2 }} />;
  if (failed) return <ErrorBox error={failed.error} onRetry={() => void failed.refetch()} />;
  const flip = (code: string, on: boolean) => onChange({ default_channels: on ? [...defaults, code] : defaults.filter((c) => c !== code) });
  return (
    <>
      <Row name={t("task.inApp")}>
        <span className={styles.faint}>{t("notify.alwaysOn")}</span>
      </Row>
      {all.map((one) => (
        <Row
          key={one.channel}
          name={
            <>
              {one.channel_name} {one.linked ? <Tag color="success">{t("notify.linked")}</Tag> : <Tag>{t("notify.notLinked")}</Tag>}
            </>
          }
          about={one.linked ? one.display_name : undefined}
        >
          {one.linked ? (
            <Checkbox checked={defaults.includes(one.channel)} onChange={(e) => flip(one.channel, e.target.checked)}>
              {t("notify.newTaskDefault")}
            </Checkbox>
          ) : (
            <Button size="small" href={MESSAGE_UI_BASE} target="_blank" rel="noopener noreferrer">
              {t("notify.link")}
            </Button>
          )}
        </Row>
      ))}
    </>
  );
}

function Quiet({ value, onChange }: { value: NotificationSettingsOut["quiet_hours"]; onChange: Change }) {
  return (
    <Row name={t("notify.quietHours")} about={t("notify.quietHint")}>
      {value && (
        <TimePicker.RangePicker
          aria-label={t("notify.quietHours")}
          format={CLOCK}
          order={false}
          allowClear={false}
          style={{ width: 190 }}
          value={[dayjs(value.start, CLOCK), dayjs(value.end, CLOCK)]}
          onChange={(range) => range?.[0] && range[1] && onChange({ quiet_hours: { start: range[0].format(CLOCK), end: range[1].format(CLOCK) } })}
        />
      )}
      <Switch aria-label={t("notify.quietHours")} checked={value !== null} onChange={(on) => onChange({ quiet_hours: on ? NIGHT : null })} />
    </Row>
  );
}

export function NotificationSettings() {
  const { message } = App.useApp();
  const settingsQ = useNotificationSettings();
  const save = useSaveNotificationSettings();
  const now = settingsQ.data;
  if (settingsQ.isPending) return <Skeleton active paragraph={{ rows: 4 }} />;
  if (!now) return <ErrorBox error={settingsQ.error} onRetry={() => void settingsQ.refetch()} />;
  if (!now.enabled) return <EmptyState>{t("reminder.noChannel")}</EmptyState>;
  const { enabled: _, ...kept } = now;
  const change: Change = (part) => save.mutate({ ...kept, ...part }, { onError: (e) => message.error(errorText(e)) });
  return (
    <div className={styles.settings}>
      <Card size="small" title={t("notify.channels")}>
        <Channels onChange={change} />
        <Quiet value={now.quiet_hours} onChange={change} />
      </Card>
      <Card size="small" title={t("reminder.manualChats")}>
        {REMINDERS.map(({ key, name, about }) => (
          <Row key={key} name={name} about={about}>
            <Switch aria-label={name} checked={now[key]} disabled={save.isPending} onChange={(on) => change({ [key]: on })} />
          </Row>
        ))}
      </Card>
    </div>
  );
}

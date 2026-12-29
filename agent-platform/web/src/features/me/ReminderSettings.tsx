"use client";

import { ErrorBox, errorText } from "@atlas/ui";
import { App, Card, Empty, Skeleton, Switch } from "antd";

import { t } from "@/i18n";
import { useReminderSettings, useSaveReminderSettings } from "@/api/reminders";

const KINDS = [
  { key: "waiting", name: t("reminder.pending"), about: t("reminder.pendingHint") },
  { key: "ended", name: t("reminder.finished"), about: t("reminder.finishedHint") },
] as const;

export function ReminderSettings() {
  const { message } = App.useApp();
  const q = useReminderSettings();
  const save = useSaveReminderSettings();
  if (q.isPending) return <Skeleton active paragraph={{ rows: 2 }} />;
  if (q.isLoadingError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const now = q.data;
  if (!now?.enabled) return <Empty description={t("reminder.noChannel")} />;
  return (
    <div style={{ maxWidth: 760 }}>
      <p style={{ margin: "0 0 10px", color: "var(--fg-2)" }}>
        {t("reminder.channelHint")}
      </p>
      <Card>
        {KINDS.map((kind, i) => (
          <label
            key={kind.key}
            style={{ display: "flex", alignItems: "center", gap: 16, marginTop: i ? 20 : 0, cursor: "pointer" }}
          >
            <span style={{ flex: 1 }}>
              <b>{kind.name}</b>
              <span style={{ display: "block", fontSize: 13, color: "var(--fg-3)", marginTop: 2 }}>{kind.about}</span>
            </span>
            <Switch
              checked={now[kind.key]}
              loading={save.isPending && save.variables[kind.key] !== now[kind.key]}
              disabled={save.isPending}
              onChange={(on) =>
                save.mutate(
                  { waiting: now.waiting, ended: now.ended, [kind.key]: on },
                  { onError: (e) => message.error(errorText(e)) },
                )
              }
            />
          </label>
        ))}
      </Card>
      <p style={{ marginTop: 10, fontSize: 13, color: "var(--fg-3)" }}>
        {t("reminder.scope")}
      </p>
    </div>
  );
}

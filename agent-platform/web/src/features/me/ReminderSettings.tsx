"use client";

import { ErrorBox, errorText } from "@atlas/ui";
import { App, Card, Empty, Skeleton, Switch } from "antd";

import { useReminderSettings, useSaveReminderSettings } from "@/api/reminders";

const KINDS = [
  { key: "waiting", name: "待处理", about: "智能体等待你批准、回答或接管，一段时间内没有处理时通知" },
  { key: "ended", name: "运行结束", about: "运行较久的对话完成或未完成，且你没有在查看时通知" },
] as const;

export function ReminderSettings() {
  const { message } = App.useApp();
  const q = useReminderSettings();
  const save = useSaveReminderSettings();
  if (q.isPending) return <Skeleton active paragraph={{ rows: 2 }} />;
  if (q.isLoadingError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const now = q.data;
  if (!now?.enabled) return <Empty description="企业尚未接入消息渠道" />;
  return (
    <div style={{ maxWidth: 760 }}>
      <p style={{ margin: "0 0 10px", color: "var(--fg-2)" }}>
        通知通过钉钉等聊天软件发送，按用户中心的手机号匹配你的账号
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
        手动停止的对话不通知；在聊天软件或其他应用中发起的对话，由对应的应用通知
      </p>
    </div>
  );
}

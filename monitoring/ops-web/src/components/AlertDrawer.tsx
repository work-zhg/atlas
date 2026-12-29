"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, RowActions } from "@atlas/ui";
import { Button, Descriptions, Drawer } from "antd";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";
import { monitoring, useCan } from "@/lib/api";
import { type Alert, useAct } from "@/lib/monitoring";

import { AlertTag, KIND, lasted, logsUrl } from "./alert";
import { LevelTag, MessageState } from "./tags";

type Told = Alert["told"][number];

export function AlertDrawer({ alert: a, onSilence, onClose }: { alert: Alert; onSilence: () => void; onClose: () => void }) {
  const can = useCan();
  const act = useAct();
  const router = useRouter();
  const logs = logsUrl(a);
  return (
    <Drawer
      open
      width={680}
      title={a.name}
      onClose={onClose}
      footer={
        <div className="ops-row" style={{ justifyContent: "flex-end" }}>
          {a.config_uuid && <Button onClick={() => router.push(`/configs/edit?id=${a.config_uuid}`)}>{t("alert.viewRule")}</Button>}
          {logs && <Button href={logs}>{t("alert.viewLogs")}</Button>}
          {!a.ended_at && !a.silence && (
            <Button type="primary" disabled={!can.write} title={can.hint} onClick={onSilence}>
              {t("alert.silence")}
            </Button>
          )}
        </div>
      }
    >
      <Descriptions
        column={1}
        items={[
          { key: "object", label: t("alert.target"), children: a.object },
          { key: "kind", label: t("common.type"), children: KIND[a.kind] },
          { key: "status", label: t("common.status"), children: <AlertTag alert={a} /> },
          ...(a.silence ? [{ key: "silence", label: t("alert.silence"), children: t("alert.silencedUntil", { until: dateTime(a.silence.until), by: a.silence.by, reason: a.silence.reason }) }] : []),
          ...(a.values.length ? [{ key: "values", label: a.ended_at ? t("alert.valueBefore") : t("alert.value"), children: a.values.join(t("text.join")) }] : []),
          { key: "condition", label: t("rule.conditions"), children: a.condition || a.summary || "—" },
          { key: "started", label: t("alert.firedAt"), children: dateTime(a.started_at) },
          ...(a.ended_at ? [{ key: "ended", label: t("alert.resolvedAt"), children: dateTime(a.ended_at) }] : []),
          { key: "lasted", label: t("alert.lasted"), children: lasted(a) },
        ]}
      />
      {(a.kind === "business" || a.told.length > 0) && (
        <>
          <div className="ops-subhead">{t("alert.notifications")}</div>
          <DataTable<Told>
            inset
            rowKey={(t) => `${t.channel}:${t.level}`}
            dataSource={a.told}
            empty={t("alert.noNotifications")}
            columns={[
              { title: t("channel.recipients"), dataIndex: "channel" },
              { title: t("rule.severity"), width: 80, render: (_, t) => <LevelTag level={t.level} /> },
              { title: t("common.result"), minWidth: 160, render: (_, t) => <MessageState status={t.status} error={t.error} /> },
              { title: t("common.time"), width: 180, render: (_, t) => dateTime(t.at) },
              {
                title: t("common.actions"),
                width: 90,
                render: (_, one) =>
                  one.status === "failed" &&
                  one.message_uuid && (
                    <RowActions
                      items={[
                        {
                          key: "retry",
                          label: t("alert.resend"),
                          primary: true,
                          disabled: !can.write,
                          hint: can.hint,
                          onClick: () => void act(() => monitoring.post(`/monitoring/messages/${one.message_uuid!}/retry`), t("alert.resent")),
                        },
                      ]}
                    />
                  ),
              },
            ]}
          />
        </>
      )}
    </Drawer>
  );
}

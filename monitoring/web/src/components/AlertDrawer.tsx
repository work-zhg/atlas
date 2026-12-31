"use client";

import type { AlertOut, NoticeOut } from "@atlas/api-types/monitoring";
import { DataTable, dateTime, ErrorBox, RowActions, usePaging } from "@atlas/ui";
import { Button, Descriptions, Drawer, Spin } from "antd";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";
import { useAlert, useAlertTrend, useNotices } from "@/lib/hooks";

import styles from "./biz.module.css";
import { AlertTag, END, LevelTag, NOTICE, SentTag, sourceOf } from "./tags";
import { TrendChart } from "./TrendChart";

const LOGS = `${process.env.NEXT_PUBLIC_LOGS_UI_BASE ?? "/logquery-ops-ui"}/search`;

export function AlertDrawer({ id, onSilence, onWake, onClose }: { id: string; onSilence: () => void; onWake: () => void; onClose: () => void }) {
  const router = useRouter();
  const { data: alert, error, refetch } = useAlert(id);
  return (
    <Drawer
      open
      width={680}
      title={alert?.name ?? t("alert.one")}
      onClose={onClose}
      footer={
        alert && (
          <div className={styles.footer}>
            {alert.service && (
              <Button href={`${LOGS}?service=${encodeURIComponent(alert.service)}`} target="_blank" rel="noopener">
                {t("alert.viewLogs")}
              </Button>
            )}
            <Button onClick={() => router.push(`/rules/${alert.rule_uuid}`)}>{t("alert.viewRule")}</Button>
            {alert.state === "firing" && (
              <Button type="primary" onClick={onSilence}>
                {t("silence.do")}
              </Button>
            )}
            {alert.state === "silenced" && (
              <Button onClick={onWake}>{t("silence.undo")}</Button>
            )}
          </div>
        )
      }
    >
      {alert ? <Detail alert={alert} /> : error ? <ErrorBox error={error} onRetry={() => void refetch()} /> : <Spin style={{ display: "block", marginTop: 80 }} />}
    </Drawer>
  );
}

function Detail({ alert }: { alert: AlertOut }) {
  const { silence, ended_at, end_reason } = alert;
  return (
    <>
      <Descriptions
        column={1}
        styles={{ label: { width: 120 } }}
        items={[
          ...(alert.object ? [{ key: "object", label: t("alert.object"), children: alert.object }] : []),
          { key: "state", label: t("common.status"), children: <AlertTag state={alert.state} /> },
          ...(silence
            ? [{ key: "silence", label: t("silence.do"), children: silence.reason ? t("silence.by", { day: silence.until, who: silence.by, reason: silence.reason }) : t("silence.byPlain", { day: silence.until, who: silence.by }) }]
            : []),
          { key: "level", label: t("level.title"), children: <LevelTag level={alert.level} /> },
          { key: "value", label: ended_at ? t("alert.lastValue") : t("alert.value"), children: <b>{alert.value}</b> },
          { key: "condition", label: t("rule.conditions"), children: alert.condition },
          { key: "source", label: t("rule.source"), children: sourceOf(alert) },
          { key: "started", label: t("alert.firedAt"), children: dateTime(alert.started_at) },
          ...(ended_at
            ? [
                { key: "ended", label: t("alert.recoveredAt"), children: dateTime(ended_at) },
                { key: "why", label: t("alert.endReason"), children: end_reason ? END[end_reason] : "—" },
              ]
            : []),
          ...(alert.data_until ? [{ key: "until", label: t("data.untilLabel"), children: dateTime(alert.data_until) }] : []),
        ]}
      />
      {!ended_at && <Trend alert={alert} />}
      <div className={styles.heading}>{t("notice.title")}</div>
      <Notices alert={alert} />
    </>
  );
}

function Trend({ alert }: { alert: AlertOut }) {
  const { data, error, isLoadingError, refetch } = useAlertTrend(alert.alert_uuid);
  if (data && !data.data?.points.length) return null;
  return (
    <>
      <div className={styles.heading}>{t("trend.title")}</div>
      {isLoadingError ? (
        <ErrorBox error={error} onRetry={() => void refetch()} />
      ) : data?.data ? (
        <TrendChart trend={data.data} engine={alert.engine} height={200} />
      ) : (
        <Spin style={{ display: "block", margin: "60px 0" }} />
      )}
    </>
  );
}

function Notices({ alert }: { alert: AlertOut }) {
  const act = useAct();
  const paging = usePaging();
  const { data, error, isLoading, refetch } = useNotices(alert.alert_uuid, paging.page);
  return (
    <DataTable<NoticeOut>
      inset
      rowKey="notice_uuid"
      dataSource={data?.data}
      loading={isLoading}
      error={error}
      onRetry={() => void refetch()}
      empty={t("notice.none")}
      pagination={paging.pagination(data?.total)}
      columns={[
        { title: t("common.time"), width: 170, render: (_, n) => dateTime(n.at) },
        { title: t("common.type"), width: 110, render: (_, n) => NOTICE[n.kind] },
        { title: t("notice.to"), dataIndex: "channel" },
        { title: t("common.result"), render: (_, n) => <SentTag status={n.status} error={n.error} /> },
        {
          title: t("common.actions"),
          width: 100,
          render: (_, n) =>
            n.status === "failed" && (
              <RowActions
                items={[
                  {
                    key: "resend",
                    label: t("notice.resend"),
                    primary: true,
                    onClick: () => void act(() => api.post(`/notices/${n.notice_uuid}/resend`), t("notice.resent")),
                  },
                ]}
              />
            ),
        },
      ]}
    />
  );
}

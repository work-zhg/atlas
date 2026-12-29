"use client";

import { ErrorBox, errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Descriptions, Drawer, Skeleton, Space, Timeline } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { useRecord, type RecordRef } from "@/lib/hooks";

import { RecordStatus } from "./RecordStatus";

const PERSON = { queued: t("send.waiting"), sending: t("send.sending"), sent: t("send.sent"), failed: t("send.failed"), unknown: t("send.unknown") };

export function RecordDrawer({ at, onClose }: { at: RecordRef | null; onClose: () => void }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const q = useRecord(at);
  const [busy, setBusy] = useState(false);
  const r = at ? q.data : undefined;

  const act = async (what: "resend" | "settle") => {
    if (!r) return;
    setBusy(true);
    try {
      await (what === "resend" ? api.post(`/records/out/${r.id}/resend`) : api.post(`/records/out/${r.id}/settle`));
      message.success(what === "resend" ? t("record.resent") : t("record.markedDelivered"));
    } catch (e) {
      message.error(errorText(e));
    }
    setBusy(false);
    await Promise.all([qc.invalidateQueries({ queryKey: ["record"] }), qc.invalidateQueries({ queryKey: ["records"] })]);
  };
  const resend = () =>
    r?.status === "unknown"
      ? modal.confirm({
          title: t("record.confirmResend"),
          content: t("record.resendEffect"),
          okText: t("record.resend"),
          onOk: () => act("resend"),
        })
      : void act("resend");

  return (
    <Drawer
      open={at !== null}
      width={560}
      title={t("record.detail")}
      onClose={onClose}
      footer={
        r?.can_resend && (
          <Space style={{ display: "flex", justifyContent: "flex-end" }}>
            {(r.status === "unmatched" || r.status === "partial") && r.bot_name && (
              <Link href={`/matches?bot=${r.bot_id}&show=unmatched`}>{t("record.viewMatch")}</Link>
            )}
            {r.status === "unknown" && (
              <Button disabled={busy} onClick={() => void act("settle")}>
                {t("record.markDelivered")}
              </Button>
            )}
            <Button type="primary" loading={busy} onClick={resend}>
              {t("record.resend")}
            </Button>
          </Space>
        )
      }
    >
      {q.isLoadingError ? (
        <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      ) : !r ? (
        <Skeleton active />
      ) : (
        <>
          <Descriptions
            column={1}
            size="small"
            items={[
              { key: "status", label: t("common.status"), children: <RecordStatus record={r} /> },
              { key: "direction", label: t("record.direction"), children: r.direction === "in" ? t("record.received") : t("common.send") },
              { key: "who", label: r.direction === "in" ? t("record.sender") : t("record.recipients"), children: r.people > 1 ? t("record.people", { count: r.people }) : r.who },
              { key: "bot", label: t("common.bot"), children: r.bot_name ?? t("common.deleted") },
              { key: "system", label: t("bot.system"), children: r.system_name ?? "—" },
              { key: "channel", label: t("bot.channel"), children: r.channel_name ?? "—" },
              { key: "at", label: t("common.time"), children: when(r.at) },
            ]}
          />
          <h3 className="ms-h3">{t("record.process")}</h3>
          <Timeline
            items={r.steps.map((s, n) => ({
              key: n,
              color: s.ok ? "blue" : "red",
              children: (
                <>
                  {s.text}
                  {s.note && <div className="ms-sub">{s.note}</div>}
                  {s.at && <div className="ms-sub">{when(s.at)}</div>}
                </>
              ),
            }))}
          />
          {r.recipients.length > 0 && (
            <>
              <h3 className="ms-h3">{t("record.recipients")}</h3>
              <ul className="ms-people">
                {r.recipients.map((p, n) => (
                  <li key={n}>
                    <span>{p.name}</span>
                    <span className={p.status === "failed" ? "ms-bad" : "ms-muted"}>
                      {PERSON[p.status]}
                      {p.reason && t("record.withReason", { reason: p.reason })}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <h3 className="ms-h3">{t("record.content")}</h3>
          {r.private ? (
            <Alert type="info" showIcon message={t("record.private")} />
          ) : (
            <div className="ms-bubble">
              <b>{r.title}</b>
              <div className="ms-muted">{r.text ?? t("record.expired")}</div>
            </div>
          )}
        </>
      )}
    </Drawer>
  );
}

"use client";

import type { LastSendOut } from "@atlas/api-types/message";
import { usePathParams } from "@atlas/site";
import { ErrorBox, errorText, PageHead, RowActions } from "@atlas/ui";
import { Alert, App, Button, Card, Descriptions, Skeleton } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { BotStatus, CredentialModal, EditBotDrawer, useDeleteBot, useSwitchBot } from "@/components/bots";
import { Manager } from "@/components/Manager";
import { RecordDrawer } from "@/components/RecordDrawer";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { useBot, type RecordRef } from "@/lib/hooks";

const SENT = { queued: t("send.waiting"), sending: t("send.sending"), sent: t("common.succeeded"), failed: t("common.failed"), unknown: t("send.unknown") };

function BotDetail() {
  const { id } = usePathParams("/bots/[id]");
  const router = useRouter();
  const { message } = App.useApp();
  const q = useBot(id);
  const switching = useSwitchBot();
  const remove = useDeleteBot(() => router.replace("/bots"));
  const [editing, setEditing] = useState<"info" | "credential" | null>(null);
  const [testing, setTesting] = useState(false);
  const [shown, setShown] = useState<RecordRef | null>(null);

  if (q.isLoadingError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const bot = q.data;
  if (!bot) return <Skeleton active />;
  const last = bot.last_send;

  const test = async () => {
    setTesting(true);
    try {
      const { record_id } = await api.post(`/bots/${id}/test`);
      setShown({ direction: "out", id: record_id });
    } catch (e) {
      message.error(errorText(e));
    }
    setTesting(false);
  };

  return (
    <>
      <PageHead
        back="/bots"
        title={bot.name}
        tags={<BotStatus bot={bot} />}
        extra={
          <>
            {bot.kind === "app" && <Button onClick={() => router.push(`/matches?bot=${bot.id}`)}>{t("bot.matches")}</Button>}
            <Button onClick={() => router.push(`/records?bot=${bot.id}`)}>{t("bot.records")}</Button>
            {bot.status === "ready" && (
              <Button type="primary" loading={testing} onClick={() => void test()}>
                {t("bot.sendTest")}
              </Button>
            )}
            {bot.status === "disabled" && (
              <Button type="primary" onClick={() => void switching.enable(bot)}>
                {t("common.enable")}
              </Button>
            )}
            <RowActions
              items={[
                { key: "edit", label: t("common.edit"), onClick: () => setEditing("info") },
                { key: "credential", label: t("bot.changeCredential"), onClick: () => setEditing("credential") },
                bot.status !== "disabled" && switching.item(bot),
                { key: "delete", label: t("common.delete"), danger: true, onClick: () => remove(bot) },
              ]}
            />
          </>
        }
      />
      {bot.status === "invalid" && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={bot.reason ?? t("bot.badCredential")}
          action={
            <Button size="small" onClick={() => setEditing("credential")}>
              {t("bot.changeCredential")}
            </Button>
          }
        />
      )}
      <Card>
        <Descriptions
          column={2}
          items={[
            { key: "system", label: t("bot.system"), children: bot.system_name },
            { key: "channel", label: t("bot.channel"), children: bot.channel_name },
            { key: "by", label: t("bot.createdBy"), children: bot.created_by },
            { key: "at", label: t("common.createdAt"), children: when(bot.created_at) },
            ...(bot.kind === "app" ? [{ key: "in", label: t("bot.lastReceived"), children: when(bot.last_in_at) }] : []),
            {
              key: "out",
              label: t("bot.lastSent"),
              children: last ? sentText(last) : "—",
            },
          ]}
        />
      </Card>
      {editing === "info" && <EditBotDrawer bot={bot} onClose={() => setEditing(null)} />}
      {editing === "credential" && <CredentialModal bot={bot} onClose={() => setEditing(null)} />}
      <RecordDrawer at={shown} onClose={() => setShown(null)} />
    </>
  );
}

function sentText({ at, status, reason }: NonNullable<LastSendOut>) {
  const said = { time: when(at), status: SENT[status] };
  return reason ? t("bot.lastSentBecause", { ...said, reason }) : t("bot.lastSentWith", said);
}

export default function BotPage() {
  return (
    <Manager>
      <BotDetail />
    </Manager>
  );
}

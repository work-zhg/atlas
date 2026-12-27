"use client";

import { usePathParams } from "@atlas/site";
import { ErrorBox, errorText, PageHead, RowActions } from "@atlas/ui";
import { Alert, App, Button, Card, Descriptions, Skeleton } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { BotStatus, CredentialModal, EditBotDrawer, useDeleteBot, useSwitchBot } from "@/components/bots";
import { Manager } from "@/components/Manager";
import { RecordDrawer } from "@/components/RecordDrawer";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { useBot, type RecordRef } from "@/lib/hooks";

const SENT = { queued: "等待发送", sending: "发送中", sent: "成功", failed: "失败", unknown: "结果未知" };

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
            {bot.kind === "app" && <Button onClick={() => router.push(`/matches?bot=${bot.id}`)}>账号匹配</Button>}
            <Button onClick={() => router.push(`/records?bot=${bot.id}`)}>消息记录</Button>
            {bot.status === "ready" && (
              <Button type="primary" loading={testing} onClick={() => void test()}>
                发送测试消息
              </Button>
            )}
            {bot.status === "disabled" && (
              <Button type="primary" onClick={() => void switching.enable(bot)}>
                启用
              </Button>
            )}
            <RowActions
              items={[
                { key: "edit", label: "编辑", onClick: () => setEditing("info") },
                { key: "credential", label: "更换凭据", onClick: () => setEditing("credential") },
                bot.status !== "disabled" && switching.item(bot),
                { key: "delete", label: "删除", danger: true, onClick: () => remove(bot) },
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
          message={bot.reason ?? "凭据已失效"}
          action={
            <Button size="small" onClick={() => setEditing("credential")}>
              更换凭据
            </Button>
          }
        />
      )}
      <Card>
        <Descriptions
          column={2}
          items={[
            { key: "system", label: "所属应用", children: bot.system_name },
            { key: "channel", label: "渠道", children: bot.channel_name },
            { key: "by", label: "创建人", children: bot.created_by },
            { key: "at", label: "创建时间", children: when(bot.created_at) },
            ...(bot.kind === "app" ? [{ key: "in", label: "最近收到消息", children: when(bot.last_in_at) }] : []),
            {
              key: "out",
              label: "最近发送消息",
              children: last ? `${when(last.at)}（${SENT[last.status]}${last.reason ? `：${last.reason}` : ""}）` : "—",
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

export default function BotPage() {
  return (
    <Manager>
      <BotDetail />
    </Manager>
  );
}

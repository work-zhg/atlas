"use client";

import { usePathParams } from "@atlas/site";
import { ErrorBox, errorText, PageHead } from "@atlas/ui";
import { App, Button, Card, Descriptions, Skeleton, Space, Tag } from "antd";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { BotStatus, CredentialModal, useSwitchBot } from "@/components/bots";
import { Manager } from "@/components/Manager";
import { RecordDrawer } from "@/components/RecordDrawer";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { useBot, type RecordRef } from "@/lib/hooks";

function Line({ title, note, children }: { title: string; note?: ReactNode; children?: ReactNode }) {
  return (
    <div className="ms-line">
      <div>
        <b>{title}</b>
        {note && <div className="ms-muted ms-xs">{note}</div>}
      </div>
      {children}
    </div>
  );
}

function Health({ ok, idle }: { ok: boolean; idle?: string }) {
  return idle ? <Tag>{idle}</Tag> : ok ? <Tag color="success">正常</Tag> : <Tag color="error">异常</Tag>;
}

function BotDetail() {
  const { id } = usePathParams("/bots/[id]");
  const { message } = App.useApp();
  const q = useBot(id);
  const { enable, disable } = useSwitchBot();
  const [editing, setEditing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [shown, setShown] = useState<RecordRef | null>(null);

  if (q.isLoadingError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const bot = q.data;
  if (!bot) return <Skeleton active />;
  const off = bot.status === "disabled";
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
        sub={bot.reason}
        extra={
          <Space>
            {bot.status === "ready" ? (
              <>
                <Button danger onClick={() => disable(bot)}>
                  停用
                </Button>
                <Button type="primary" loading={testing} onClick={() => void test()}>
                  发送测试
                </Button>
              </>
            ) : (
              <Button type="primary" onClick={() => void (off ? enable(bot) : setEditing(true))}>
                {off ? "启用" : "更换凭据"}
              </Button>
            )}
          </Space>
        }
      />
      <Card title="基本信息" size="small" className="ms-card">
        <Descriptions
          column={2}
          size="small"
          items={[
            { key: "system", label: "所属系统", children: bot.system_name },
            { key: "channel", label: "渠道", children: bot.channel_name },
            { key: "by", label: "创建人", children: bot.created_by },
            { key: "at", label: "创建时间", children: when(bot.created_at) },
          ]}
        />
      </Card>
      <Card title="运行状态" size="small" className="ms-card">
        <Line title="凭据" note={bot.status === "invalid" ? bot.reason : undefined}>
          <Health ok={bot.status !== "invalid"} />
        </Line>
        <Line title="消息接收连接" note={`最近收到消息：${when(bot.last_in_at)}`}>
          <Health ok={bot.connected} idle={off ? "已停用" : undefined} />
        </Line>
        <Line title="最近一次发送" note={last ? `${when(last.at)}${last.reason ? ` · ${last.reason}` : ""}` : undefined}>
          <Health ok={last?.status === "sent"} idle={last ? undefined : "暂无"} />
        </Line>
      </Card>
      <Card title="管理" size="small" className="ms-card">
        <Line title="凭据" note={`${bot.fields.map((f) => f.label).join("、")}，已加密存储`}>
          <Button onClick={() => setEditing(true)}>更换</Button>
        </Line>
        <Line title="消息记录" note="该机器人收发的消息">
          <Link href={`/records?bot=${bot.id}`}>查看</Link>
        </Line>
        <Line title="账号匹配" note="能通过该机器人接收通知的员工">
          <Link href={`/matches?bot=${bot.id}`}>查看</Link>
        </Line>
        <Line title="删除" note={`请在 ${bot.system_name} 中操作`} />
      </Card>
      {editing && <CredentialModal bot={bot} onClose={() => setEditing(false)} />}
      <RecordDrawer at={shown} onClose={() => setShown(null)} />
    </>
  );
}

export default function BotPage() {
  return (
    <Manager>
      <div className="ms-page">
        <BotDetail />
      </div>
    </Manager>
  );
}

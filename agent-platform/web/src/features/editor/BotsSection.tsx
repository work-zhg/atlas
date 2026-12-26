"use client";

import type { AgentBotOut, AgentChannelOut } from "@atlas/api-types/agent";
import { ErrorBox, errorText } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Modal, Skeleton, Tag } from "antd";
import { useState } from "react";

import { useAgentBots } from "@/api/bots";
import { relativeTime } from "@/lib/format";
import { http } from "@/lib/http";

import styles from "./studio.module.css";

function BotStatus({ bot }: { bot: AgentBotOut }) {
  if (bot.status === "missing") return <Tag color="error">创建未完成</Tag>;
  if (bot.status === "invalid") return <Tag color="error">凭据失效</Tag>;
  if (bot.status === "disabled") return <Tag>已停用</Tag>;
  return bot.connected ? <Tag color="success">已连接</Tag> : <Tag color="warning">未连接</Tag>;
}

function describe(channel: AgentChannelOut): string {
  const { bot } = channel;
  if (!bot) return "未添加，通知由默认智能体的机器人发送";
  if (bot.status === "missing") return "请删除后重新添加";
  if (bot.reason) return bot.reason;
  return bot.last_in_at ? `最近收到消息：${relativeTime(bot.last_in_at)}` : "还没有收到过消息";
}

function CredentialModal({
  agentId,
  channel,
  onClose,
}: {
  agentId: string;
  channel: AgentChannelOut;
  onClose: () => void;
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<Record<string, string>>();
  const replacing = channel.bot !== null;
  const save = useMutation({
    mutationFn: (credential: Record<string, string>) =>
      replacing
        ? http.put(`/v1/agents/${agentId}/bots/${channel.code}/credential`, { credential })
        : http.post(`/v1/agents/${agentId}/bots`, { channel: channel.code, credential }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["agent-bots", agentId] });
      message.success(replacing ? "已更换凭据" : "已添加");
      onClose();
    },
    onError: (e) => message.error(errorText(e)),
  });
  return (
    <Modal
      open
      title={replacing ? `更换凭据：${channel.name}` : `添加机器人：${channel.name}`}
      okText={replacing ? "更换" : "添加"}
      cancelText="取消"
      confirmLoading={save.isPending}
      onCancel={onClose}
      onOk={() => form.submit()}
    >
      {!replacing && (
        <ol style={{ paddingLeft: 20, margin: "0 0 16px" }}>
          {channel.steps.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      )}
      <Form form={form} layout="vertical" autoComplete="off" onFinish={(v) => save.mutate(v)}>
        {channel.fields.map((f) => (
          <Form.Item key={f.code} name={f.code} label={f.label} rules={[{ required: true, whitespace: true, message: `请填写 ${f.label}` }]}>
            {f.secret ? <Input.Password autoComplete="new-password" /> : <Input />}
          </Form.Item>
        ))}
      </Form>
    </Modal>
  );
}

export function BotsSection({ agentId }: { agentId: string }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const bots = useAgentBots(agentId);
  const [editing, setEditing] = useState<AgentChannelOut | null>(null);

  if (bots.isLoading) return <Skeleton active paragraph={{ rows: 1 }} />;
  if (bots.isLoadingError) return <ErrorBox error={bots.error} onRetry={() => void bots.refetch()} />;
  const canManage = bots.data?.can_manage ?? false;

  const remove = (channel: AgentChannelOut) =>
    modal.confirm({
      title: `删除${channel.name}机器人？`,
      content: "删除后，员工不能再从这个渠道和智能体对话。已有的对话仍可以在网页上查看。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await http.del(`/v1/agents/${agentId}/bots/${channel.code}`);
          await qc.invalidateQueries({ queryKey: ["agent-bots", agentId] });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <>
      {bots.data?.channels.map((c) => (
        <div key={c.code} className={styles.cap}>
          <div className={styles.capText}>
            <b>
              {c.name} {c.bot && <BotStatus bot={c.bot} />}
            </b>
            <div>{describe(c)}</div>
          </div>
          {canManage &&
            (c.bot ? (
              <>
                {c.bot.status !== "missing" && (
                  <Button size="small" onClick={() => setEditing(c)}>
                    更换凭据
                  </Button>
                )}
                <Button size="small" danger onClick={() => remove(c)}>
                  删除
                </Button>
              </>
            ) : (
              <Button size="small" onClick={() => setEditing(c)}>
                添加机器人
              </Button>
            ))}
        </div>
      ))}
      <p className={styles.hint} style={{ marginTop: 6 }}>
        {canManage
          ? "机器人向对话发起人发送待处理和运行结束的通知。只有对智能体有使用权限的员工能和机器人对话；以使用者身份运行的智能体只支持单聊。"
          : "只有所有者能修改"}
      </p>
      {editing && <CredentialModal agentId={agentId} channel={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

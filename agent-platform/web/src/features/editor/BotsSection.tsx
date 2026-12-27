"use client";

import type { AgentBotOut, AgentChannelOut } from "@atlas/api-types/agent";
import { ErrorBox, errorText, useDebounced } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Modal, Select, Skeleton, Tag } from "antd";
import { useState } from "react";

import { useAgentBots, useBotCandidates } from "@/api/bots";
import { relativeTime } from "@/lib/format";
import { http } from "@/lib/http";

import styles from "./studio.module.css";

function BotStatus({ bot }: { bot: AgentBotOut }) {
  if (bot.status === "missing") return <Tag color="error">已删除</Tag>;
  if (bot.status === "invalid") return <Tag color="error">凭据失效</Tag>;
  if (bot.status === "disabled") return <Tag>已停用</Tag>;
  return bot.connected ? <Tag color="success">已连接</Tag> : <Tag color="warning">未连接</Tag>;
}

function describe(channel: AgentChannelOut): string {
  const { bot } = channel;
  if (!bot) return "未选择，通知由默认智能体的机器人发送";
  if (bot.status === "missing") return "机器人已在消息服务删除，请重新选择";
  const state = bot.reason ?? (bot.last_in_at ? `最近收到消息：${relativeTime(bot.last_in_at)}` : "还没有收到过消息");
  return bot.name ? `${bot.name} · ${state}` : state;
}

function SelectBotModal({ agentId, channel, onClose }: { agentId: string; channel: AgentChannelOut; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{ bot_id: string }>();
  const [typed, setTyped] = useState("");
  const found = useBotCandidates(agentId, channel.code, useDebounced(typed.trim(), 300));
  const save = useMutation({
    mutationFn: (v: { bot_id: string }) => http.put(`/v1/agents/${agentId}/bots/${channel.code}`, v),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["agent-bots"] });
      message.success("已保存");
      onClose();
    },
    onError: (e) => message.error(errorText(e)),
  });
  const hidden = (found.data?.total ?? 0) - (found.data?.items.length ?? 0);
  return (
    <Modal
      open
      title={`选择机器人：${channel.name}`}
      okText="保存"
      cancelText="取消"
      confirmLoading={save.isPending}
      onCancel={onClose}
      onOk={() => form.submit()}
    >
      <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)}>
        <Form.Item
          name="bot_id"
          label="机器人"
          extra={hidden > 0 ? `还有 ${hidden} 个未显示，请按名称搜索` : "机器人由管理员在消息服务创建，所属应用为 Agent 平台"}
          rules={[{ required: true, message: "请选择机器人" }]}
        >
          <Select
            showSearch
            filterOption={false}
            onSearch={setTyped}
            loading={found.isFetching}
            placeholder="搜索机器人名称"
            notFoundContent={found.isError ? "加载失败，请重试" : found.isFetching ? "加载中" : typed ? "没有符合条件的机器人" : "暂无可用机器人"}
            options={found.data?.items
              .filter((b) => b.id !== channel.bot?.id)
              .map((b) => ({ value: b.id, label: b.taken ? `${b.name}（已被其他智能体使用）` : b.name, disabled: b.taken }))}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function BotsSection({ agentId }: { agentId: string }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const bots = useAgentBots(agentId);
  const [choosing, setChoosing] = useState<AgentChannelOut | null>(null);

  if (bots.isLoading) return <Skeleton active paragraph={{ rows: 1 }} />;
  if (bots.isLoadingError) return <ErrorBox error={bots.error} onRetry={() => void bots.refetch()} />;
  const canManage = bots.data?.can_manage ?? false;

  const remove = (channel: AgentChannelOut) =>
    modal.confirm({
      title: `移除${channel.name}机器人？`,
      content: "移除后，员工不能再从这个渠道和智能体对话。机器人保留在消息服务，已有的对话仍可以在网页上查看。",
      okText: "移除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await http.del(`/v1/agents/${agentId}/bots/${channel.code}`);
          await qc.invalidateQueries({ queryKey: ["agent-bots"] });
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
          {canManage && (
            <>
              <Button size="small" onClick={() => setChoosing(c)}>
                {c.bot ? "更换" : "选择机器人"}
              </Button>
              {c.bot && (
                <Button size="small" danger onClick={() => remove(c)}>
                  移除
                </Button>
              )}
            </>
          )}
        </div>
      ))}
      <p className={styles.hint} style={{ marginTop: 6 }}>
        {canManage
          ? "机器人向对话发起人发送待处理和运行结束的通知。只有对智能体有使用权限的员工能和机器人对话；以使用者身份运行的智能体只支持单聊。"
          : "只有所有者能修改"}
      </p>
      {choosing && <SelectBotModal agentId={agentId} channel={choosing} onClose={() => setChoosing(null)} />}
    </>
  );
}

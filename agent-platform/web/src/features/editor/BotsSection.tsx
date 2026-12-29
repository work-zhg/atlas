"use client";

import type { AgentBotOut, AgentChannelOut } from "@atlas/api-types/agent";
import { ErrorBox, errorText, useDebounced } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Modal, Select, Skeleton, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useAgentBots, useBotCandidates } from "@/api/bots";
import { relativeTime } from "@/lib/format";
import { http } from "@/lib/http";

import styles from "./studio.module.css";

function BotStatus({ bot }: { bot: AgentBotOut }) {
  if (bot.status === "missing") return <Tag color="error">{t("common.deleted")}</Tag>;
  if (bot.status === "invalid") return <Tag color="error">{t("bot.credentialInvalid")}</Tag>;
  if (bot.status === "disabled") return <Tag>{t("common.disabled")}</Tag>;
  return bot.connected ? <Tag color="success">{t("bot.connected")}</Tag> : <Tag color="warning">{t("bot.notConnected")}</Tag>;
}

function describe(channel: AgentChannelOut): string {
  const { bot } = channel;
  if (!bot) return t("bot.noneSelected");
  if (bot.status === "missing") return t("bot.deletedElsewhere");
  const state = bot.reason ?? (bot.last_in_at ? t("bot.lastMessage", { time: relativeTime(bot.last_in_at) }) : t("bot.noMessages"));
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
      message.success(t("common.saved"));
      onClose();
    },
    onError: (e) => message.error(errorText(e)),
  });
  const hidden = (found.data?.total ?? 0) - (found.data?.items.length ?? 0);
  return (
    <Modal
      open
      title={t("bot.chooseFor", { name: channel.name })}
      okText={t("common.save")}
      cancelText={t("common.cancel")}
      confirmLoading={save.isPending}
      onCancel={onClose}
      onOk={() => form.submit()}
    >
      <Form form={form} layout="vertical" onFinish={(v) => save.mutate(v)}>
        <Form.Item
          name="bot_id"
          label={t("common.bot")}
          extra={hidden > 0 ? t("bot.hiddenCount", { count: hidden }) : t("bot.createdByAdmin")}
          rules={[{ required: true, message: t("bot.required") }]}
        >
          <Select
            showSearch
            filterOption={false}
            onSearch={setTyped}
            loading={found.isFetching}
            placeholder={t("bot.search")}
            notFoundContent={found.isError ? t("bot.loadFailed") : found.isFetching ? t("bot.loading") : typed ? t("bot.noMatch") : t("bot.empty")}
            options={found.data?.items
              .filter((b) => b.id !== channel.bot?.id)
              .map((b) => ({ value: b.id, label: b.taken ? t("bot.usedByOther", { name: b.name }) : b.name, disabled: b.taken }))}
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
      title: t("bot.confirmRemove", { name: channel.name }),
      content: t("bot.removeWarning"),
      okText: t("common.remove"),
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
                {c.bot ? t("common.replace") : t("bot.choose")}
              </Button>
              {c.bot && (
                <Button size="small" danger onClick={() => remove(c)}>
                  {t("common.remove")}
                </Button>
              )}
            </>
          )}
        </div>
      ))}
      <p className={styles.hint} style={{ marginTop: 6 }}>
        {canManage
          ? t("bot.hint")
          : t("studio.ownerOnly")}
      </p>
      {choosing && <SelectBotModal agentId={agentId} channel={choosing} onClose={() => setChoosing(null)} />}
    </>
  );
}

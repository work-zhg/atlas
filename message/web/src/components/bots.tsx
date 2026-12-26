"use client";

import type { BotOut } from "@atlas/api-types/message";
import { errorText, type RowAction } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Form, Input, Modal, Select, Tag } from "antd";
import { useState } from "react";

import { api } from "@/lib/api";
import { useOptions } from "@/lib/hooks";

export function BotStatus({ bot }: { bot: Pick<BotOut, "status" | "connected"> }) {
  if (bot.status === "disabled") return <Tag>已停用</Tag>;
  if (bot.status === "invalid") return <Tag color="error">凭据失效</Tag>;
  return bot.connected ? <Tag color="success">正常</Tag> : <Tag color="warning">未连接</Tag>;
}

export function useSwitchBot() {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const change = async (id: string, to: "disable" | "enable") => {
    try {
      await (to === "disable" ? api.post(`/bots/${id}/disable`) : api.post(`/bots/${id}/enable`));
      message.success(to === "disable" ? "已停用" : "已启用");
    } catch (e) {
      message.error(errorText(e));
    }
    await qc.invalidateQueries({ queryKey: ["bots"] });
  };
  const enable = (bot: BotOut) => change(bot.id, "enable");
  const disable = (bot: BotOut) =>
    modal.confirm({
      title: `停用「${bot.name}」？`,
      content: "停用后，机器人将停止收发消息，可随时重新启用。",
      okText: "停用",
      okButtonProps: { danger: true },
      onOk: () => change(bot.id, "disable"),
    });
  return {
    enable,
    item: (bot: BotOut): RowAction =>
      bot.status === "disabled"
        ? { key: "enable", label: "启用", onClick: () => void enable(bot) }
        : { key: "disable", label: "停用", danger: true, onClick: () => disable(bot) },
  };
}

export function SourceFilters({
  system,
  channel,
  onChange,
}: {
  system?: string;
  channel?: string;
  onChange: (next: { system?: string; channel?: string }) => void;
}) {
  const options = useOptions();
  const pick = (rows?: { code: string; name: string }[]) => rows?.map((r) => ({ value: r.code, label: r.name }));
  return (
    <>
      <Select
        allowClear
        showSearch
        optionFilterProp="label"
        aria-label="所属应用"
        placeholder="全部应用"
        style={{ width: 150 }}
        value={system}
        options={pick(options.data?.systems)}
        onChange={(v?: string) => onChange({ system: v, channel })}
      />
      <Select
        allowClear
        showSearch
        optionFilterProp="label"
        aria-label="渠道"
        placeholder="全部渠道"
        style={{ width: 130 }}
        value={channel}
        options={pick(options.data?.channels)}
        onChange={(v?: string) => onChange({ system, channel: v })}
      />
    </>
  );
}

export function CredentialModal({
  bot,
  onClose,
}: {
  bot: { id: string; name: string; fields: { code: string; label: string; secret: boolean }[] };
  onClose: () => void;
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<Record<string, string>>();
  const [saving, setSaving] = useState(false);
  const save = async (credential: Record<string, string>) => {
    setSaving(true);
    try {
      await api.post(`/bots/${bot.id}/credential`, { credential });
      message.success("凭据已更换");
      await qc.invalidateQueries({ queryKey: ["bots"] });
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };
  return (
    <Modal
      open
      title="更换凭据"
      okText="验证并保存"
      confirmLoading={saving}
      onOk={() => form.submit()}
      onCancel={onClose}
    >
      <Form form={form} layout="vertical" autoComplete="off" onFinish={(v) => void save(v)}>
        {bot.fields.map((f) => (
          <Form.Item
            key={f.code}
            name={f.code}
            label={f.label}
            rules={[{ required: true, whitespace: true, message: `请输入 ${f.label}` }]}
          >
            {f.secret ? <Input.Password autoComplete="new-password" /> : <Input />}
          </Form.Item>
        ))}
      </Form>
    </Modal>
  );
}

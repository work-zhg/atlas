"use client";

import type { BotDetailOut, BotOut, OptionsOut } from "@atlas/api-types/message";
import { errorText, FormDrawer, type RowAction } from "@atlas/ui";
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

export function useDeleteBot(onDeleted: () => void) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  return (bot: BotOut) =>
    modal.confirm({
      title: `删除「${bot.name}」？`,
      content: `删除后不可恢复，「${bot.system_name}」中使用该机器人的功能将无法收发消息。渠道中的应用不会同步删除。`,
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/bots/${bot.id}`);
        } catch (e) {
          message.error(errorText(e));
          return;
        }
        message.success("已删除");
        onDeleted();
        await qc.invalidateQueries({ queryKey: ["bots"], refetchType: "none" });
      },
    });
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

type ChannelForm = OptionsOut["channels"][number];

function CredentialFields({ channel }: { channel: ChannelForm }) {
  return channel.fields.map((f) => (
    <Form.Item
      key={f.code}
      name={["credential", f.code]}
      label={f.required ? f.label : `${f.label}（选填）`}
      rules={[{ required: f.required, whitespace: true, message: `请输入 ${f.label}` }]}
    >
      {f.secret ? <Input.Password autoComplete="new-password" /> : <Input />}
    </Form.Item>
  ));
}

function OptionFields({ channel }: { channel: ChannelForm }) {
  return channel.options.map((o) => (
    <Form.Item key={o.code} name={["options", o.code]} label={`${o.label}（选填）`} extra={o.hint}>
      <Input maxLength={200} />
    </Form.Item>
  ));
}

const NAME_RULES = [{ required: true, whitespace: true, message: "请输入名称" }];

function filled(values: Record<string, string | undefined> = {}): Record<string, string> {
  return Object.fromEntries(Object.entries(values).flatMap(([k, v]) => (v?.trim() ? [[k, v.trim()]] : [])));
}

function useSave(onClose: () => void) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [saving, setSaving] = useState(false);
  const save = async (work: () => Promise<unknown>, done: string) => {
    setSaving(true);
    try {
      await work();
      message.success(done);
      await qc.invalidateQueries({ queryKey: ["bots"] });
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };
  return { saving, save };
}

interface NewBot {
  name: string;
  system: string;
  channel: string;
  credential: Record<string, string | undefined>;
  options?: Record<string, string | undefined>;
}

export function CreateBotDrawer({ onClose }: { onClose: () => void }) {
  const options = useOptions();
  const [form] = Form.useForm<NewBot>();
  const code = Form.useWatch("channel", form);
  const channel = options.data?.channels.find((c) => c.code === code);
  const { saving, save } = useSave(onClose);
  const create = ({ credential, options: chosen, ...v }: NewBot) =>
    save(() => api.post("/bots", { ...v, credential: filled(credential), options: filled(chosen) }), "已创建");
  return (
    <FormDrawer title="创建机器人" okText="创建" busy={saving} onClose={onClose} onSubmit={() => form.submit()}>
      <Form form={form} layout="vertical" autoComplete="off" onFinish={(v) => void create(v)}>
        <Form.Item name="name" label="名称" rules={NAME_RULES}>
          <Input maxLength={50} placeholder="例如：日志助手" />
        </Form.Item>
        <Form.Item
          name="system"
          label="所属应用"
          tooltip="机器人收到的消息投递至该应用，创建后不可修改"
          rules={[{ required: true, message: "请选择所属应用" }]}
        >
          <Select showSearch optionFilterProp="label" options={options.data?.systems.map((s) => ({ value: s.code, label: s.name }))} />
        </Form.Item>
        <Form.Item name="channel" label="渠道" rules={[{ required: true, message: "请选择渠道" }]}>
          <Select showSearch optionFilterProp="label" options={options.data?.channels.map((c) => ({ value: c.code, label: c.name }))} />
        </Form.Item>
        {channel && (
          <div key={channel.code}>
            <ol style={{ paddingLeft: 20, margin: "0 0 16px" }}>
              {channel.steps.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ol>
            <CredentialFields channel={channel} />
            <OptionFields channel={channel} />
          </div>
        )}
      </Form>
    </FormDrawer>
  );
}

export function EditBotDrawer({ bot, onClose }: { bot: BotDetailOut; onClose: () => void }) {
  const [form] = Form.useForm<Pick<NewBot, "name" | "options">>();
  const { saving, save } = useSave(onClose);
  return (
    <FormDrawer title="编辑机器人" busy={saving} onClose={onClose} onSubmit={() => form.submit()}>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ name: bot.name, options: bot.options }}
        onFinish={(v) => void save(() => api.put(`/bots/${bot.id}`, { name: v.name, options: filled(v.options) }), "已保存")}
      >
        <Form.Item name="name" label="名称" rules={NAME_RULES}>
          <Input maxLength={50} />
        </Form.Item>
        <OptionFields channel={bot.channel_form} />
      </Form>
    </FormDrawer>
  );
}

export function CredentialModal({ bot, onClose }: { bot: BotDetailOut; onClose: () => void }) {
  const [form] = Form.useForm<Pick<NewBot, "credential">>();
  const { saving, save } = useSave(onClose);
  return (
    <Modal open title="更换凭据" okText="验证并保存" confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose}>
      <Form
        form={form}
        layout="vertical"
        autoComplete="off"
        onFinish={(v) => void save(() => api.post(`/bots/${bot.id}/credential`, { credential: filled(v.credential) }), "凭据已更换")}
      >
        <CredentialFields channel={bot.channel_form} />
      </Form>
    </Modal>
  );
}

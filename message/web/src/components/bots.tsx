"use client";

import type { BotDetailOut, BotOut, OptionsOut } from "@atlas/api-types/message";
import { errorText, FormDrawer, type RowAction } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Form, Input, Modal, Select, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useOptions } from "@/lib/hooks";

export function BotStatus({ bot }: { bot: Pick<BotOut, "status" | "connected"> }) {
  if (bot.status === "disabled") return <Tag>{t("common.disabled")}</Tag>;
  if (bot.status === "invalid") return <Tag color="error">{t("bot.credentialInvalid")}</Tag>;
  return bot.connected ? <Tag color="success">{t("common.normal")}</Tag> : <Tag color="warning">{t("bot.offline")}</Tag>;
}

export function useSwitchBot() {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const change = async (id: string, to: "disable" | "enable") => {
    try {
      await (to === "disable" ? api.post(`/bots/${id}/disable`) : api.post(`/bots/${id}/enable`));
      message.success(to === "disable" ? t("common.disabled") : t("common.enabled"));
    } catch (e) {
      message.error(errorText(e));
    }
    await qc.invalidateQueries({ queryKey: ["bots"] });
  };
  const enable = (bot: BotOut) => change(bot.id, "enable");
  const disable = (bot: BotOut) =>
    modal.confirm({
      title: t("common.confirmDisable", { name: bot.name }),
      content: t("bot.disableEffect"),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      onOk: () => change(bot.id, "disable"),
    });
  return {
    enable,
    item: (bot: BotOut): RowAction =>
      bot.status === "disabled"
        ? { key: "enable", label: t("common.enable"), onClick: () => void enable(bot) }
        : { key: "disable", label: t("common.disable"), danger: true, onClick: () => disable(bot) },
  };
}

export function useDeleteBot(onDeleted: () => void) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  return (bot: BotOut) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: bot.name }),
      content: t("bot.deleteEffect", { name: bot.system_name }),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/bots/${bot.id}`);
        } catch (e) {
          message.error(errorText(e));
          return;
        }
        message.success(t("common.deleted"));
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
        aria-label={t("bot.system")}
        placeholder={t("bot.allSystems")}
        style={{ width: 150 }}
        value={system}
        options={pick(options.data?.systems)}
        onChange={(v?: string) => onChange({ system: v, channel })}
      />
      <Select
        allowClear
        showSearch
        optionFilterProp="label"
        aria-label={t("bot.channel")}
        placeholder={t("bot.allChannels")}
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
      label={f.required ? f.label : t("bot.optionalField", { label: f.label })}
      rules={[{ required: f.required, whitespace: true, message: t("bot.enterField", { label: f.label }) }]}
    >
      {f.secret ? <Input.Password autoComplete="new-password" /> : <Input />}
    </Form.Item>
  ));
}

function OptionFields({ channel }: { channel: ChannelForm }) {
  return channel.options.map((o) => (
    <Form.Item key={o.code} name={["options", o.code]} label={t("bot.optionalField", { label: o.label })} extra={o.hint}>
      <Input maxLength={200} />
    </Form.Item>
  ));
}

const NAME_RULES = [{ required: true, whitespace: true, message: t("common.enterName") }];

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
    save(() => api.post("/bots", { ...v, credential: filled(credential), options: filled(chosen) }), t("common.created"));
  return (
    <FormDrawer title={t("bot.create")} okText={t("common.create")} busy={saving} onClose={onClose} onSubmit={() => form.submit()}>
      <Form form={form} layout="vertical" autoComplete="off" onFinish={(v) => void create(v)}>
        <Form.Item name="name" label={t("common.name")} rules={NAME_RULES}>
          <Input maxLength={50} placeholder={t("bot.nameExample")} />
        </Form.Item>
        <Form.Item
          name="system"
          label={t("bot.system")}
          tooltip={t("bot.systemNote")}
          rules={[{ required: true, message: t("bot.enterSystem") }]}
        >
          <Select showSearch optionFilterProp="label" options={options.data?.systems.map((s) => ({ value: s.code, label: s.name }))} />
        </Form.Item>
        <Form.Item name="channel" label={t("bot.channel")} rules={[{ required: true, message: t("bot.enterChannel") }]}>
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
    <FormDrawer title={t("bot.edit")} busy={saving} onClose={onClose} onSubmit={() => form.submit()}>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ name: bot.name, options: bot.options }}
        onFinish={(v) => void save(() => api.put(`/bots/${bot.id}`, { name: v.name, options: filled(v.options) }), t("common.saved"))}
      >
        <Form.Item name="name" label={t("common.name")} rules={NAME_RULES}>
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
    <Modal open title={t("bot.changeCredential")} okText={t("bot.verifyAndSave")} confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose}>
      <Form
        form={form}
        layout="vertical"
        autoComplete="off"
        onFinish={(v) => void save(() => api.post(`/bots/${bot.id}/credential`, { credential: filled(v.credential) }), t("bot.credentialChanged"))}
      >
        <CredentialFields channel={bot.channel_form} />
      </Form>
    </Modal>
  );
}

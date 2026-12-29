"use client";

import { useLocales } from "@atlas/ops-ui";
import { FormDrawer, useDebounced } from "@atlas/ui";
import { locale } from "@atlas/web-core";
import { Form, Input, Segmented, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { monitoring } from "@/lib/api";
import { type Channel, useAct, useBots, usePeople } from "@/lib/monitoring";

interface PersonOption {
  value: string;
  label: string;
}

interface Values {
  name: string;
  addresses?: string[];
  bot_uuid?: string;
  people?: PersonOption[];
  system_alerts: Channel["system_alerts"];
  locale?: string;
}

export const KIND: Record<Channel["kind"], string> = { bot: t("channel.groupBot"), mail: t("channel.email"), person: t("channel.person") };
export const SYSTEM_ALERTS: Record<Channel["system_alerts"], string> = { none: t("channel.receiveNone"), critical: t("channel.receiveCritical"), all: t("common.all") };

export function ChannelForm({ channel, onClose }: { channel: Channel | null; onClose: () => void }) {
  const [kind, setKind] = useState(channel?.kind ?? "bot");
  const [form] = Form.useForm<Values>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const locales = useLocales();
  const oldWebhook = channel?.kind === "bot" && !channel.bot && !!channel.url_hint;

  const submit = async (v: Values) => {
    const body = { name: v.name, kind, bot_uuid: v.bot_uuid ?? null, addresses: v.addresses ?? [], people: v.people?.map((p) => p.value) ?? [], system_alerts: v.system_alerts, locale: v.locale ?? channel?.locale ?? null };
    setSaving(true);
    const ok = await act(() => (channel ? monitoring.put(`/monitoring/channels/${channel.channel_uuid}`, body) : monitoring.post("/monitoring/channels", body)), t("common.saved"));
    setSaving(false);
    if (ok) onClose();
  };

  return (
    <FormDrawer title={channel ? t("channel.edit") : t("channel.new")} busy={saving} onClose={onClose} onSubmit={() => form.submit()}>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          name: channel?.name,
          addresses: channel?.addresses,
          bot_uuid: channel?.bot?.uuid,
          people: channel?.people.map((p) => ({ value: p.uid, label: p.name })),
          system_alerts: channel?.system_alerts ?? "none",
          locale: channel?.locale ?? locale(),
        }}
        onFinish={(v) => void submit(v)}
      >
        <Form.Item name="name" label={t("common.name")} rules={[{ required: true, whitespace: true, message: t("common.enterName") }]}>
          <Input maxLength={60} placeholder={t("channel.nameExample")} />
        </Form.Item>
        <Form.Item label={t("common.type")}>
          <Segmented
            value={kind}
            onChange={(next) => {
              setKind(next);
              form.resetFields(["bot_uuid"]);
            }}
            disabled={!!channel}
            options={(["bot", "mail", "person"] as const).map((value) => ({ value, label: KIND[value] }))}
          />
        </Form.Item>
        {kind !== "mail" && (
          <Form.Item
            name="bot_uuid"
            label={t("common.bot")}
            extra={oldWebhook ? t("channel.webhookNote", { hint: channel.url_hint }) : undefined}
            rules={[{ required: !oldWebhook, message: t("channel.enterBot") }]}
          >
            <BotSelect kind={kind} current={channel?.bot ?? null} />
          </Form.Item>
        )}
        {kind === "mail" && (
          <Form.Item name="addresses" label={t("channel.emails")} rules={[{ required: true, message: t("channel.enterEmails") }]}>
            <Select mode="tags" open={false} suffixIcon={null} tokenSeparators={[",", " ", "，", ";"]} placeholder={t("channel.emailsHint")} />
          </Form.Item>
        )}
        {kind === "person" && (
          <Form.Item name="people" label={t("channel.people")} tooltip={t("channel.peopleNote")} rules={[{ required: true, message: t("channel.enterPeople") }]}>
            <PeopleSelect />
          </Form.Item>
        )}
        {locales.length > 0 && (
          <Form.Item name="locale" label={t("channel.language")} tooltip={kind === "person" ? t("channel.languagePerson") : undefined}>
            <Select options={locales.map(({ code, name }) => ({ value: code, label: name }))} />
          </Form.Item>
        )}
        <Form.Item name="system_alerts" label={t("channel.systemAlerts")} tooltip={t("channel.systemNote")}>
          <Segmented options={(["none", "critical", "all"] as const).map((value) => ({ value, label: SYSTEM_ALERTS[value] }))} />
        </Form.Item>
      </Form>
    </FormDrawer>
  );
}

function BotSelect({
  kind,
  current,
  ...control
}: {
  kind: Channel["kind"];
  current: Channel["bot"];
  id?: string;
  value?: string;
  onChange?: (v: string) => void;
}) {
  const [typed, setTyped] = useState("");
  const found = useBots(kind, useDebounced(typed.trim(), 300));
  const rows = found.data?.data.map((b) => ({ value: b.uuid, label: t("channel.botOption", { name: b.name, channel: b.channel_name }) })) ?? [];
  const held = current && !typed && !rows.some((r) => r.value === current.uuid) ? [{ value: current.uuid, label: current.name ?? t("channel.botUnavailable") }] : [];
  const none = found.data?.open === false ? t("channel.noMessaging") : typed ? t("channel.noBotMatch") : t("channel.noBots");
  return (
    <Select
      {...control}
      showSearch
      filterOption={false}
      onSearch={setTyped}
      loading={found.isFetching}
      placeholder={t("channel.searchBots")}
      notFoundContent={found.isError ? t("channel.loadFailed") : found.isFetching ? t("channel.loading") : none}
      options={[...held, ...rows]}
    />
  );
}

function PeopleSelect({ id, value, onChange }: { id?: string; value?: PersonOption[]; onChange?: (v: PersonOption[]) => void }) {
  const [typed, setTyped] = useState("");
  const found = usePeople(useDebounced(typed.trim(), 300));
  return (
    <Select
      id={id}
      mode="multiple"
      labelInValue
      value={value}
      onChange={(v: PersonOption[]) => onChange?.(v.map(({ value: uid, label }) => ({ value: uid, label })))}
      onSearch={setTyped}
      filterOption={false}
      optionLabelProp="label"
      loading={found.isFetching}
      placeholder={t("channel.searchPeople")}
      notFoundContent={found.isError ? t("channel.loadFailed") : found.isFetching ? t("channel.loading") : t("channel.noPeople")}
      options={found.data?.data.map((p) => ({ value: p.uid, label: p.name, account: p.account }))}
      optionRender={(o) => (
        <>
          {o.label} <span className="ops-muted">{o.data.account}</span>
        </>
      )}
    />
  );
}

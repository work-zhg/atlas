"use client";

import type { BizChannelOut, ChannelKind } from "@atlas/api-types/monitoring";
import { useLocales } from "@atlas/shell-ui";
import { FormDrawer, useDebounced } from "@atlas/ui";
import { locale } from "@atlas/web-core";
import { Alert, Form, Input, Segmented, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";
import { useBots, usePeople } from "@/lib/hooks";

import styles from "./biz.module.css";

type Kind = Exclude<ChannelKind, "mail">;

interface PersonOption {
  value: string;
  label: string;
}

interface Values {
  name: string;
  bot_uuid: string;
  people?: PersonOption[];
  locale?: string;
}

const MESSAGE_BOTS = "/message-ui/bots";

export const KIND: Record<ChannelKind, string> = { bot: t("channel.groupBot"), person: t("channel.person"), mail: t("common.email") };

export function ChannelForm({ channel, onClose }: { channel: BizChannelOut | null; onClose: () => void }) {
  const act = useAct();
  const locales = useLocales();
  const [form] = Form.useForm<Values>();
  const [kind, setKind] = useState<Kind>(channel?.kind === "person" ? "person" : "bot");
  const [saving, setSaving] = useState(false);
  const bots = useBots(kind, "");
  const none = !channel && bots.data?.total === 0;

  const submit = async (v: Values) => {
    const body = { name: v.name, kind, bot_uuid: v.bot_uuid, people: v.people?.map((p) => p.value) ?? [], locale: v.locale ?? channel?.locale ?? locale() };
    setSaving(true);
    const ok = await act(() => (channel ? api.put(`/channels/${channel.channel_uuid}`, body) : api.post("/channels", body)), t("common.saved"));
    setSaving(false);
    if (ok) onClose();
  };

  return (
    <FormDrawer
      title={channel ? t("channel.edit") : t("channel.new")}
      busy={saving}
      disabled={none}
      hint={none ? t("channel.noBots") : undefined}
      onClose={onClose}
      onSubmit={() => form.submit()}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          name: channel?.name,
          bot_uuid: channel?.bot?.uuid,
          people: channel?.people.map((p) => ({ value: p.uid, label: p.name })),
          locale: channel?.locale ?? locale(),
        }}
        onFinish={(v) => void submit(v)}
      >
        <Form.Item name="name" label={t("common.name")} rules={[{ required: true, whitespace: true, message: t("common.enterName") }]}>
          <Input maxLength={60} placeholder={t("channel.nameExample")} />
        </Form.Item>
        <Form.Item label={t("common.type")}>
          <Segmented<Kind>
            value={kind}
            disabled={!!channel}
            onChange={(next) => {
              setKind(next);
              form.resetFields(["bot_uuid"]);
            }}
            options={(["bot", "person"] as const).map((value) => ({ value, label: KIND[value] }))}
          />
        </Form.Item>
        {none ? (
          <Alert type="warning" showIcon message={t("channel.noBots")} action={<a href={MESSAGE_BOTS}>{t("channel.createBot")}</a>} />
        ) : (
          <>
            <Form.Item name="bot_uuid" label={t("common.bot")} rules={[{ required: true, message: t("channel.enterBot") }]}>
              <BotSelect kind={kind} current={channel?.bot ?? null} />
            </Form.Item>
            {kind === "person" && (
              <Form.Item name="people" label={t("channel.people")} rules={[{ required: true, message: t("channel.enterPeople") }]}>
                <PeopleSelect />
              </Form.Item>
            )}
            {locales.length > 1 && (
              <Form.Item name="locale" label={t("channel.language")}>
                <Select options={locales.map(({ code, name }) => ({ value: code, label: name }))} />
              </Form.Item>
            )}
          </>
        )}
      </Form>
    </FormDrawer>
  );
}

function BotSelect({ kind, current, ...control }: { kind: Kind; current: BizChannelOut["bot"]; id?: string; value?: string; onChange?: (v: string) => void }) {
  const [typed, setTyped] = useState("");
  const found = useBots(kind, useDebounced(typed.trim(), 300));
  const rows = found.data?.data.map((b) => ({ value: b.uuid, label: t("channel.botOption", { name: b.name, platform: b.channel_name }) })) ?? [];
  const held = current && !typed && !rows.some((r) => r.value === current.uuid) ? [{ value: current.uuid, label: current.name ?? t("channel.botUnavailable") }] : [];
  return (
    <Select
      {...control}
      showSearch
      filterOption={false}
      onSearch={setTyped}
      loading={found.isFetching}
      placeholder={t("channel.searchBots")}
      notFoundContent={found.isError ? t("common.loadFailed") : found.isFetching ? t("common.loading") : t("common.nothingFound")}
      options={[...held, ...rows]}
    />
  );
}

function PeopleSelect({ id, value, onChange }: { id?: string; value?: PersonOption[]; onChange?: (v: PersonOption[]) => void }) {
  const [typed, setTyped] = useState("");
  const found = usePeople(useDebounced(typed.trim(), 300));
  const idle = !typed.trim();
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
      notFoundContent={idle ? null : found.isError ? t("common.loadFailed") : found.isFetching ? t("common.loading") : t("common.nothingFound")}
      options={idle ? [] : found.data?.data.map((p) => ({ value: p.uid, label: p.name, account: p.account }))}
      optionRender={(o) => (
        <>
          {o.label} <span className={styles.sub}>{o.data.account}</span>
        </>
      )}
    />
  );
}

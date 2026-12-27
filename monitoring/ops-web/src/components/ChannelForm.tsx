"use client";

import { FormDrawer, useDebounced } from "@atlas/ui";
import { Form, Input, Segmented, Select } from "antd";
import { useState } from "react";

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
}

export const KIND: Record<Channel["kind"], string> = { bot: "群机器人", mail: "邮件", person: "个人" };
export const SYSTEM_ALERTS: Record<Channel["system_alerts"], string> = { none: "不接收", critical: "仅严重", all: "全部" };

export function ChannelForm({ channel, onClose }: { channel: Channel | null; onClose: () => void }) {
  const [kind, setKind] = useState(channel?.kind ?? "bot");
  const [form] = Form.useForm<Values>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const oldWebhook = channel?.kind === "bot" && !channel.bot && !!channel.url_hint;

  const submit = async (v: Values) => {
    const body = { name: v.name, kind, bot_uuid: v.bot_uuid ?? null, addresses: v.addresses ?? [], people: v.people?.map((p) => p.value) ?? [], system_alerts: v.system_alerts };
    setSaving(true);
    const ok = await act(() => (channel ? monitoring.put(`/monitoring/channels/${channel.channel_uuid}`, body) : monitoring.post("/monitoring/channels", body)), "已保存");
    setSaving(false);
    if (ok) onClose();
  };

  return (
    <FormDrawer title={channel ? "编辑渠道" : "新建渠道"} busy={saving} onClose={onClose} onSubmit={() => form.submit()}>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          name: channel?.name,
          addresses: channel?.addresses,
          bot_uuid: channel?.bot?.uuid,
          people: channel?.people.map((p) => ({ value: p.uid, label: p.name })),
          system_alerts: channel?.system_alerts ?? "none",
        }}
        onFinish={(v) => void submit(v)}
      >
        <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请输入名称" }]}>
          <Input maxLength={60} placeholder="例如：财务群" />
        </Form.Item>
        <Form.Item label="类型">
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
            label="机器人"
            extra={oldWebhook ? `当前使用已保存的 Webhook 地址（${channel.url_hint}），选择机器人后替换` : undefined}
            rules={[{ required: !oldWebhook, message: "请选择机器人" }]}
          >
            <BotSelect kind={kind} current={channel?.bot ?? null} />
          </Form.Item>
        )}
        {kind === "mail" && (
          <Form.Item name="addresses" label="收件人" rules={[{ required: true, message: "请输入收件人" }]}>
            <Select mode="tags" open={false} suffixIcon={null} tokenSeparators={[",", " ", "，", ";"]} placeholder="输入邮箱地址后按回车" />
          </Form.Item>
        )}
        {kind === "person" && (
          <Form.Item name="people" label="接收人" tooltip="按手机号匹配对应平台的账号" rules={[{ required: true, message: "请选择接收人" }]}>
            <PeopleSelect />
          </Form.Item>
        )}
        <Form.Item name="system_alerts" label="系统告警" tooltip="服务不可用、磁盘快满等平台自身的告警。严重告警每小时重复通知；警告仅白天通知，每天一次">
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
  const rows = found.data?.data.map((b) => ({ value: b.uuid, label: `${b.name}（${b.channel_name}）` })) ?? [];
  const held = current && !typed && !rows.some((r) => r.value === current.uuid) ? [{ value: current.uuid, label: current.name ?? "机器人不可用" }] : [];
  const none = found.data?.open === false ? "未接入消息服务" : typed ? "没有符合条件的机器人" : "暂无可用机器人，请先在消息服务创建，所属应用选择监控告警";
  return (
    <Select
      {...control}
      showSearch
      filterOption={false}
      onSearch={setTyped}
      loading={found.isFetching}
      placeholder="搜索机器人名称"
      notFoundContent={found.isError ? "加载失败，请重试" : found.isFetching ? "加载中" : none}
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
      placeholder="搜索姓名或账号"
      notFoundContent={found.isError ? "加载失败，请重试" : found.isFetching ? "加载中" : "没有符合条件的用户"}
      options={found.data?.data.map((p) => ({ value: p.uid, label: p.name, account: p.account }))}
      optionRender={(o) => (
        <>
          {o.label} <span className="ops-muted">{o.data.account}</span>
        </>
      )}
    />
  );
}

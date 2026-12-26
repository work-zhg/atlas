"use client";

import { FormDrawer, useDebounced } from "@atlas/ui";
import { Form, Input, Segmented, Select } from "antd";
import { useState } from "react";

import { monitoring } from "@/lib/api";
import { type Channel, useAct, useMessengers, usePeople } from "@/lib/monitoring";

interface PersonOption {
  value: string;
  label: string;
}

interface Values {
  name: string;
  url?: string;
  addresses?: string[];
  platform?: string;
  people?: PersonOption[];
}

export const KIND: Record<Channel["kind"], string> = { bot: "群机器人", mail: "邮件", person: "个人" };

export function ChannelForm({ channel, onClose }: { channel: Channel | null; onClose: () => void }) {
  const [kind, setKind] = useState(channel?.kind ?? "bot");
  const [form] = Form.useForm<Values>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const { data: messengers } = useMessengers();
  const added = messengers?.data.filter((m) => m.added) ?? [];

  const submit = async (v: Values) => {
    const body = { name: v.name, kind, url: v.url || null, addresses: v.addresses ?? [], platform: v.platform ?? null, people: v.people?.map((p) => p.value) ?? [] };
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
          platform: channel?.platform ?? undefined,
          people: channel?.people.map((p) => ({ value: p.uid, label: p.name })),
        }}
        onFinish={(v) => void submit(v)}
      >
        <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请输入名称" }]}>
          <Input maxLength={60} placeholder="例如：财务群" />
        </Form.Item>
        <Form.Item label="类型">
          <Segmented
            value={kind}
            onChange={setKind}
            disabled={!!channel}
            options={(["bot", "mail", "person"] as const).filter((k) => k !== "person" || messengers?.open || kind === "person").map((value) => ({ value, label: KIND[value] }))}
          />
        </Form.Item>
        {kind === "bot" && (
          <Form.Item name="url" label="Webhook 地址" tooltip="支持飞书、钉钉、企业微信群机器人" rules={[{ required: !channel, message: "请输入 Webhook 地址" }]}>
            <Input.Password autoComplete="off" placeholder={channel ? `${channel.url_hint}（留空则不修改）` : "https://"} />
          </Form.Item>
        )}
        {kind === "mail" && (
          <Form.Item name="addresses" label="收件人" rules={[{ required: true, message: "请输入收件人" }]}>
            <Select mode="tags" open={false} suffixIcon={null} tokenSeparators={[",", " ", "，", ";"]} placeholder="输入邮箱地址后按回车" />
          </Form.Item>
        )}
        {kind === "person" && (
          <>
            <Form.Item name="platform" label="通知方式" rules={[{ required: true, message: "请选择通知方式" }]}>
              <Select disabled={!!channel} options={added.map((m) => ({ value: m.channel, label: m.channel_name }))} notFoundContent="暂无机器人，请先添加" />
            </Form.Item>
            <Form.Item name="people" label="接收人" tooltip="按手机号匹配对应平台的账号" rules={[{ required: true, message: "请选择接收人" }]}>
              <PeopleSelect />
            </Form.Item>
          </>
        )}
      </Form>
    </FormDrawer>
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

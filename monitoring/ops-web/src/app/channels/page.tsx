"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, Icon, PageHead, RowActions, useDebounced } from "@atlas/ui";
import { App, Button, Form, Input, Modal, Segmented, Select, Tag } from "antd";
import { useState } from "react";

import { ADMIN_TIP, useAct, useChannels, useMessengers, useMonitoring, usePeople, type Channel } from "@/lib/monitoring";

import { Messengers } from "./Messengers";

const BOT: Record<NonNullable<Channel["bot_format"]>, string> = { feishu: "飞书", dingtalk: "钉钉", wecom: "企业微信" };

function target(c: Channel, channelName: (code: string | null) => string): string {
  if (c.kind === "mail") return c.addresses.join("、");
  if (c.kind === "person") return `${channelName(c.platform)}通知 ${c.people.map((p) => p.name).join("、")}`;
  return c.fixed ? "群机器人" : `${c.bot_format ? BOT[c.bot_format] : ""}群机器人 ${c.url_hint}`;
}

export default function ChannelsPage() {
  const q = useChannels();
  const messengers = useMessengers();
  const { owner } = useMonitoring();
  const { modal, message } = App.useApp();
  const act = useAct();
  const [editing, setEditing] = useState<Channel | "new" | null>(null);

  const channelName = (code: string | null) => messengers.data?.data.find((m) => m.channel === code)?.channel_name ?? "";

  const test = (c: Channel) =>
    act(async (api) => {
      const { error } = await api.post(`/monitoring/channels/${c.channel_uuid}/test`);
      if (error) message.error(`发送失败：${error}`);
      else message.success("已发送，请到对应的群、邮箱或个人消息里查看");
    });
  const remove = (c: Channel) =>
    modal.confirm({
      title: `删除「${c.name}」？`,
      content: "还有告警配置用着它时删不掉。发过的记录保留。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act((api) => api.del(`/monitoring/channels/${c.channel_uuid}`), "已删除"),
    });

  return (
    <>
      <PageHead
        title="通知渠道"
        sub="群机器人、邮箱和要通知的人登记一次，配告警时直接选"
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!owner} title={owner ? undefined : ADMIN_TIP} onClick={() => setEditing("new")}>
            新建渠道
          </Button>
        }
      />
      <DataTable<Channel>
        rowKey="channel_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        empty="暂无通知渠道"
        columns={[
          {
            title: "名称",
            render: (_, c) => (
              <>
                {c.name} {c.fixed && <Tag>部署时配置</Tag>}
                {c.fixed && <div className="ops-sub">未匹配到路由的告警发送到此渠道</div>}
              </>
            ),
          },
          {
            title: "接收方",
            render: (_, c) => target(c, channelName),
          },
          { title: "最近发送", width: 170, render: (_, c) => <span className="ops-muted ops-nw">{dateTime(c.last_sent_at)}</span> },
          {
            title: "状态",
            render: (_, c) =>
              c.failures ? (
                <>
                  <Tag color="error">连续 {c.failures} 次发送失败</Tag>
                  <div className="ops-sub">{c.last_error}</div>
                </>
              ) : c.last_sent_at ? (
                <Tag color="success">正常</Tag>
              ) : (
                <Tag>未使用</Tag>
              ),
          },
          {
            width: 160,
            render: (_, c) =>
              owner && (
                <RowActions
                  items={[
                    { key: "test", label: "发送测试", primary: true, onClick: () => void test(c) },
                    !c.fixed && { key: "edit", label: "编辑", onClick: () => setEditing(c) },
                    !c.fixed && { key: "delete", label: "删除", danger: true, onClick: () => remove(c) },
                  ]}
                />
              ),
          },
        ]}
      />
      <Messengers />
      {editing && <Edit channel={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

interface Values {
  name: string;
  url?: string;
  addresses?: string[];
  platform?: string;
  people?: PersonOption[];
}

interface PersonOption {
  value: string;
  label: string;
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
      placeholder="输入姓名或账号查找"
      notFoundContent={found.isError ? "暂时查不到，请稍后再试" : found.isFetching ? "正在查找" : "没有找到"}
      options={found.data?.data.map((p) => ({ value: p.uid, label: p.name, account: p.account }))}
      optionRender={(o) => (
        <>
          {o.label} <span className="ops-muted">{o.data.account}</span>
        </>
      )}
    />
  );
}

function Edit({ channel, onClose }: { channel: Channel | null; onClose: () => void }) {
  const [kind, setKind] = useState(channel?.kind ?? "bot");
  const [form] = Form.useForm<Values>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const messengers = useMessengers();
  const added = messengers.data?.data.filter((m) => m.added) ?? [];

  const submit = async (v: Values) => {
    const body = { name: v.name, kind, url: v.url || null, addresses: v.addresses ?? [], platform: v.platform ?? null, people: v.people?.map((p) => p.value) ?? [] };
    setSaving(true);
    const ok = await act((api) => (channel ? api.put(`/monitoring/channels/${channel.channel_uuid}`, body) : api.post("/monitoring/channels", body)), "已保存");
    setSaving(false);
    if (ok) onClose();
  };

  return (
    <Modal open title={channel ? "编辑渠道" : "新建渠道"} okText="保存" confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose}>
      {!channel && (
        <Segmented
          value={kind}
          onChange={setKind}
          options={[
            { value: "bot", label: "群机器人" },
            { value: "mail", label: "邮件" },
            ...(messengers.data?.open ? [{ value: "person" as const, label: "个人" }] : []),
          ]}
          style={{ marginBottom: 16 }}
        />
      )}
      <Form form={form} layout="vertical" initialValues={{
          name: channel?.name,
          addresses: channel?.addresses,
          platform: channel?.platform ?? undefined,
          people: channel?.people.map((p) => ({ value: p.uid, label: p.name })),
        }} onFinish={(v) => void submit(v)}>
        <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请填写名称" }]}>
          <Input maxLength={60} placeholder="如：财务群" />
        </Form.Item>
        {kind === "person" && (
          <>
            <Form.Item
              name="platform"
              label="通知方式"
              extra={added.length ? undefined : "还没有机器人，请先在本页的「通知机器人」里添加"}
              rules={[{ required: true, message: "请选择通知方式" }]}
            >
              <Select disabled={!!channel} options={added.map((m) => ({ value: m.channel, label: m.channel_name }))} />
            </Form.Item>
            <Form.Item
              name="people"
              label="通知的人"
              extra="按用户中心里的手机号找到对方的账号，手机号没填或不一致的收不到"
              rules={[{ required: true, message: "请选择要通知的人" }]}
            >
              <PeopleSelect />
            </Form.Item>
          </>
        )}
        {kind === "bot" && (
          <Form.Item
            name="url"
            label="机器人地址"
            extra="飞书、钉钉、企业微信群里加机器人后得到的地址，加密保存，之后不再显示"
            rules={[{ required: !channel, message: "请填写机器人地址" }]}
          >
            <Input.Password autoComplete="off" placeholder={channel ? `现在是 ${channel.url_hint}，不换就留空` : "https://"} />
          </Form.Item>
        )}
        {kind === "mail" && (
          <Form.Item name="addresses" label="收件地址" extra="填完一个按回车" rules={[{ required: true, message: "请填写收件地址" }]}>
            <Select mode="tags" open={false} suffixIcon={null} tokenSeparators={[",", " ", "，", ";"]} />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}

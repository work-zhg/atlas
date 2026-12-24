"use client";

/**
 * 监控告警 · 通知渠道：群机器人和邮箱在这里登记一次，配告警时直接选。
 */
import { dateTime } from "@atlas/ops-ui";
import { DataTable, Icon, PageHead, RowActions } from "@atlas/ui";
import { App, Button, Form, Input, Modal, Segmented, Select, Tag } from "antd";
import { useState } from "react";

import { ADMIN_TIP, useAct, useChannels, useMonitoring, type Channel } from "@/lib/monitoring";

const BOT: Record<NonNullable<Channel["bot_format"]>, string> = { feishu: "飞书", dingtalk: "钉钉", wecom: "企业微信" };

export default function ChannelsPage() {
  const q = useChannels();
  const { owner } = useMonitoring();
  const { modal, message } = App.useApp();
  const act = useAct();
  const [editing, setEditing] = useState<Channel | "new" | null>(null);

  const test = (c: Channel) =>
    act(async (api) => {
      const { error } = await api.post(`/monitoring/channels/${c.channel_uuid}/test`);
      if (error) message.error(`没发出去：${error}`);
      else message.success("发出去了，去群里或邮箱看看");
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
        sub="群机器人和邮箱登记一次，配告警时直接选"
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
        empty="还没有渠道"
        columns={[
          {
            title: "名称",
            render: (_, c) => (
              <>
                {c.name} {c.fixed && <Tag>部署时配置</Tag>}
                {c.fixed && <div className="ops-sub">没有对上路由的告警都发到这里</div>}
              </>
            ),
          },
          {
            title: "发到哪",
            render: (_, c) => (c.kind === "mail" ? c.addresses.join("、") : c.fixed ? "群机器人" : `${c.bot_format ? BOT[c.bot_format] : ""}群机器人 ${c.url_hint}`),
          },
          { title: "最近发送", width: 170, render: (_, c) => <span className="ops-muted ops-nw">{dateTime(c.last_sent_at)}</span> },
          {
            title: "状态",
            render: (_, c) =>
              c.failures ? (
                <>
                  <Tag color="error">连着 {c.failures} 次没发出去</Tag>
                  <div className="ops-sub">{c.last_error}</div>
                </>
              ) : c.last_sent_at ? (
                <Tag color="success">正常</Tag>
              ) : (
                <Tag>还没用过</Tag>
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
      {editing && <Edit channel={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

interface Values {
  name: string;
  url?: string;
  addresses?: string[];
}

function Edit({ channel, onClose }: { channel: Channel | null; onClose: () => void }) {
  const [kind, setKind] = useState(channel?.kind ?? "bot");
  const [form] = Form.useForm<Values>();
  const [saving, setSaving] = useState(false);
  const act = useAct();

  const submit = async (v: Values) => {
    const body = { name: v.name, kind, url: v.url || null, addresses: v.addresses ?? [] };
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
          ]}
          style={{ marginBottom: 16 }}
        />
      )}
      <Form form={form} layout="vertical" initialValues={{ name: channel?.name, addresses: channel?.addresses }} onFinish={(v) => void submit(v)}>
        <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请填写名称" }]}>
          <Input maxLength={60} placeholder="如：财务群" />
        </Form.Item>
        {kind === "bot" ? (
          <Form.Item
            name="url"
            label="机器人地址"
            extra="飞书、钉钉、企业微信群里加机器人后得到的地址，加密保存，之后不再显示"
            rules={[{ required: !channel, message: "请填写机器人地址" }]}
          >
            <Input.Password autoComplete="off" placeholder={channel ? `现在是 ${channel.url_hint}，不换就留空` : "https://"} />
          </Form.Item>
        ) : (
          <Form.Item name="addresses" label="收件地址" extra="填完一个按回车" rules={[{ required: true, message: "请填写收件地址" }]}>
            <Select mode="tags" open={false} suffixIcon={null} tokenSeparators={[",", " ", "，", ";"]} />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}

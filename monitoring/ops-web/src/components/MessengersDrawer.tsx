"use client";

import { DataTable, RowActions } from "@atlas/ui";
import { App, Drawer, Form, Input, Modal, Tag } from "antd";
import { useState } from "react";

import { monitoring, useCan } from "@/lib/api";
import { type Messenger, useAct, useMessengers } from "@/lib/monitoring";

function Status({ m }: { m: Messenger }) {
  if (!m.added) return <Tag>未添加</Tag>;
  if (m.status === "ready") return <Tag color="success">正常</Tag>;
  return (
    <>
      <Tag color="error">{m.status === "invalid" ? "凭据失效" : "已停用"}</Tag>
      <div className="ops-sub">{m.reason}</div>
    </>
  );
}

export function MessengersDrawer({ onClose }: { onClose: () => void }) {
  const q = useMessengers();
  const can = useCan();
  const { modal } = App.useApp();
  const act = useAct();
  const [editing, setEditing] = useState<Messenger | null>(null);

  const remove = (m: Messenger) =>
    modal.confirm({
      title: `删除${m.channel_name}机器人？`,
      content: "正在被通知渠道使用的机器人不能删除。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act(() => monitoring.del(`/monitoring/messengers/${m.channel}`), "已删除"),
    });

  return (
    <Drawer open width={640} title="机器人" onClose={onClose}>
      <DataTable<Messenger>
        inset
        rowKey="channel"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        empty="暂无可用平台"
        columns={[
          { title: "平台", width: 130, dataIndex: "channel_name" },
          { title: "状态", minWidth: 180, render: (_, m) => <Status m={m} /> },
          {
            title: "操作",
            width: 130,
            render: (_, m) => (
              <RowActions
                items={[
                  { key: "edit", label: m.added ? "更换凭据" : "添加", primary: true, disabled: !can.own, hint: can.ownHint, onClick: () => setEditing(m) },
                  m.added && { key: "delete", label: "删除", danger: true, disabled: !can.own, hint: can.ownHint, onClick: () => remove(m) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && <CredentialModal messenger={editing} onClose={() => setEditing(null)} />}
    </Drawer>
  );
}

function CredentialModal({ messenger: m, onClose }: { messenger: Messenger; onClose: () => void }) {
  const [form] = Form.useForm<Record<string, string>>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const submit = async (credential: Record<string, string>) => {
    setSaving(true);
    const ok = await act(() => monitoring.put(`/monitoring/messengers/${m.channel}`, { credential }), m.added ? "已更换凭据" : "已添加");
    setSaving(false);
    if (ok) onClose();
  };
  return (
    <Modal open title={m.added ? `更换凭据：${m.channel_name}` : `添加${m.channel_name}机器人`} okText={m.added ? "更换" : "添加"} confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose}>
      {!m.added && (
        <ol style={{ paddingLeft: 20, margin: "0 0 16px" }}>
          {m.steps.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      )}
      <Form form={form} layout="vertical" autoComplete="off" onFinish={(v) => void submit(v)}>
        {m.fields.map((f) => (
          <Form.Item key={f.code} name={f.code} label={f.label} rules={[{ required: true, whitespace: true, message: `请输入 ${f.label}` }]}>
            {f.secret ? <Input.Password autoComplete="new-password" /> : <Input />}
          </Form.Item>
        ))}
      </Form>
    </Modal>
  );
}

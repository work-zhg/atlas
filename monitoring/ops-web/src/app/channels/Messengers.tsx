"use client";

import { DataTable, RowActions } from "@atlas/ui";
import { App, Form, Input, Modal, Tag } from "antd";
import { useState } from "react";

import { useAct, useMessengers, useMonitoring, type Messenger } from "@/lib/monitoring";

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

function CredentialModal({ messenger: m, onClose }: { messenger: Messenger; onClose: () => void }) {
  const [form] = Form.useForm<Record<string, string>>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const submit = async (credential: Record<string, string>) => {
    setSaving(true);
    const ok = await act((api) => api.put(`/monitoring/messengers/${m.channel}`, { credential }), m.added ? "已更换凭据" : "已添加");
    setSaving(false);
    if (ok) onClose();
  };
  return (
    <Modal
      open
      title={`${m.added ? "更换凭据" : "添加机器人"}：${m.channel_name}`}
      okText={m.added ? "更换" : "添加"}
      confirmLoading={saving}
      onOk={() => form.submit()}
      onCancel={onClose}
    >
      {!m.added && (
        <ol style={{ paddingLeft: 20, margin: "0 0 16px" }}>
          {m.steps.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      )}
      <Form form={form} layout="vertical" autoComplete="off" onFinish={(v) => void submit(v)}>
        {m.fields.map((f) => (
          <Form.Item key={f.code} name={f.code} label={f.label} rules={[{ required: true, whitespace: true, message: `请填写 ${f.label}` }]}>
            {f.secret ? <Input.Password autoComplete="new-password" /> : <Input />}
          </Form.Item>
        ))}
      </Form>
    </Modal>
  );
}

export function Messengers() {
  const q = useMessengers();
  const { owner } = useMonitoring();
  const { modal } = App.useApp();
  const act = useAct();
  const [editing, setEditing] = useState<Messenger | null>(null);
  if (q.data && !q.data.open) return null;

  const remove = (m: Messenger) =>
    modal.confirm({
      title: `删除${m.channel_name}机器人？`,
      content: "还有通知渠道用着它时删不掉。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act((api) => api.del(`/monitoring/messengers/${m.channel}`), "已删除"),
    });

  return (
    <section style={{ marginTop: 32 }}>
      <h3 style={{ margin: "0 0 4px" }}>通知机器人</h3>
      <div className="ops-sub" style={{ marginBottom: 12 }}>
        给个人发通知用，每个渠道一个
      </div>
      <DataTable<Messenger>
        rowKey="channel"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        empty="没有可用的渠道"
        columns={[
          { title: "渠道", dataIndex: "channel_name" },
          { title: "状态", render: (_, m) => <Status m={m} /> },
          {
            width: 200,
            render: (_, m) =>
              owner && (
                <RowActions
                  items={[
                    { key: "edit", label: m.added ? "更换凭据" : "添加机器人", primary: true, onClick: () => setEditing(m) },
                    m.added && { key: "delete", label: "删除", danger: true, onClick: () => remove(m) },
                  ]}
                />
              ),
          },
        ]}
      />
      {editing && <CredentialModal messenger={editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

"use client";

import { Form, Input, Modal, Select } from "antd";
import { useState } from "react";

import { useAct } from "@/lib/monitoring";

const HOURS = [1, 4, 12, 24, 72, 168].map((h) => ({ value: h, label: h < 24 ? `${h} 小时` : `${h / 24} 天` }));

/** 静默：期间不发消息，页面上照样看得到；恢复了自动结束。 */
export function SilenceModal({ title, ids, onClose }: { title: string; ids: string[]; onClose: () => void }) {
  const [form] = Form.useForm<{ hours: number; reason: string }>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const submit = async (v: { hours: number; reason: string }) => {
    setSaving(true);
    const ok = await act((api) => api.post("/monitoring/alerts/silence", { alert_uuids: ids, ...v }), "已静默");
    setSaving(false);
    if (ok) onClose();
  };
  return (
    <Modal open title={`静默：${title}`} okText="静默" confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose}>
      <p className="ops-muted">{ids.length > 1 ? `这 ${ids.length} 个对象` : "这个对象"}在期间不再发通知，恢复以后自动结束。</p>
      <Form form={form} layout="vertical" initialValues={{ hours: 4 }} onFinish={(v) => void submit(v)}>
        <Form.Item name="hours" label="多久">
          <Select options={HOURS} />
        </Form.Item>
        <Form.Item name="reason" label="原因" rules={[{ required: true, whitespace: true, message: "写一下为什么静默，别人看得到" }]}>
          <Input maxLength={200} placeholder="如：正在扩容，下午完成" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

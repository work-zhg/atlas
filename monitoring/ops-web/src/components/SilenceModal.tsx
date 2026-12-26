"use client";

import { Form, Input, Modal, Select } from "antd";
import { useState } from "react";

import { monitoring } from "@/lib/api";
import { type Alert, useAct } from "@/lib/monitoring";

const HOURS = [1, 4, 8, 24, 72, 168].map((h) => ({ value: h, label: h < 24 ? `${h} 小时` : `${h / 24} 天` }));

interface Values {
  hours: number;
  reason: string;
}

export function SilenceModal({ alert, onClose }: { alert: Alert; onClose: () => void }) {
  const [form] = Form.useForm<Values>();
  const [saving, setSaving] = useState(false);
  const act = useAct();
  const submit = async (v: Values) => {
    setSaving(true);
    const ok = await act(() => monitoring.post("/monitoring/alerts/silence", { alert_uuids: [alert.alert_uuid], ...v }), "已静默");
    setSaving(false);
    if (ok) onClose();
  };
  return (
    <Modal open title="静默告警" okText="静默" confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose}>
      <Form form={form} layout="vertical" initialValues={{ hours: 4 }} onFinish={(v) => void submit(v)}>
        <Form.Item label="告警">
          {alert.name}
          <div className="ops-sub">{alert.object}</div>
        </Form.Item>
        <Form.Item name="hours" label="时长">
          <Select options={HOURS} />
        </Form.Item>
        <Form.Item name="reason" label="原因" rules={[{ required: true, whitespace: true, message: "请输入原因" }]}>
          <Input maxLength={200} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

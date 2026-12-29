"use client";

import { Form, Input, Modal, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { monitoring } from "@/lib/api";
import { type Alert, useAct } from "@/lib/monitoring";

const HOURS = [1, 4, 8, 24, 72, 168].map((h) => ({ value: h, label: h < 24 ? t("silence.hours", { count: h }) : t("silence.days", { count: h / 24 }) }));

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
    const ok = await act(() => monitoring.post("/monitoring/alerts/silence", { alert_uuids: [alert.alert_uuid], ...v }), t("silence.done"));
    setSaving(false);
    if (ok) onClose();
  };
  return (
    <Modal open title={t("silence.title")} okText={t("alert.silence")} confirmLoading={saving} onOk={() => form.submit()} onCancel={onClose}>
      <Form form={form} layout="vertical" initialValues={{ hours: 4 }} onFinish={(v) => void submit(v)}>
        <Form.Item label={t("alert.alert")}>
          {alert.name}
          <div className="ops-sub">{alert.object}</div>
        </Form.Item>
        <Form.Item name="hours" label={t("silence.duration")}>
          <Select options={HOURS} />
        </Form.Item>
        <Form.Item name="reason" label={t("common.reason")} rules={[{ required: true, whitespace: true, message: t("silence.enterReason") }]}>
          <Input maxLength={200} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

"use client";

import type { SilenceChoiceOut } from "@atlas/api-types/monitoring";
import { ErrorBox, errorText, NameCell } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Form, Input, Modal, Select, Spin } from "antd";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { monthDay } from "@/lib/format";
import { useAlert } from "@/lib/hooks";

import { objectOf } from "./tags";

interface Values {
  until: string;
  reason: string;
}

const choiceText = ({ until, days }: SilenceChoiceOut) =>
  days === null ? t("silence.monthDone", { day: monthDay(until) }) : t("silence.inDays", { count: days, day: monthDay(until) });

export function SilenceModal({ id, onClose }: { id: string; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<Values>();
  const { data: alert, error, refetch } = useAlert(id);
  const silence = useMutation({
    mutationFn: (v: Values) => api.put(`/alerts/${id}/silence`, v),
    onSuccess: () => {
      message.success(t("silence.done"));
      onClose();
    },
    onError: (e) => message.error(errorText(e)),
    onSettled: () => Promise.all([qc.invalidateQueries({ queryKey: ["alerts"] }), qc.invalidateQueries({ queryKey: ["alert", id] })]),
  });
  return (
    <Modal
      open
      title={t("silence.title")}
      okText={t("silence.do")}
      okButtonProps={{ disabled: !alert, loading: silence.isPending }}
      onOk={() => form.submit()}
      onCancel={onClose}
    >
      {!alert ? (
        error ? <ErrorBox error={error} onRetry={() => void refetch()} /> : <Spin />
      ) : (
        <Form form={form} layout="vertical" initialValues={{ until: alert.silences[0]?.until }} onFinish={(v) => silence.mutate(v)}>
          <Form.Item label={t("alert.one")}>
            <NameCell name={alert.name} sub={objectOf(alert)} />
          </Form.Item>
          <Form.Item name="until" label={t("silence.until")} rules={[{ required: true }]}>
            <Select options={alert.silences.map((c) => ({ value: c.until, label: choiceText(c) }))} />
          </Form.Item>
          <Form.Item name="reason" label={t("common.reason")} rules={[{ required: true, whitespace: true, message: t("silence.enterReason") }]}>
            <Input maxLength={200} />
          </Form.Item>
        </Form>
      )}
    </Modal>
  );
}

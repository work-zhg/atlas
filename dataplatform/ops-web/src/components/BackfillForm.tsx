"use client";

import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Checkbox, DatePicker, Form, Input, Select } from "antd";
import type { Dayjs } from "dayjs";
import { useState } from "react";

import { t } from "@/i18n";
import { pipeline } from "@/lib/api";
import { LAYER, useOverview, useTables } from "@/lib/pipeline";

interface Values {
  tasks: string[];
  range: [Dayjs, Dayjs];
  with_downstream: boolean;
  reason: string;
}

export function BackfillForm({ onClose }: { onClose: () => void }) {
  const tables = useTables();
  const { data: overview } = useOverview();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<Values>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit({ range: [from, to], ...v }: Values) {
    setBusy(true);
    setError(null);
    try {
      await pipeline.post("/pipeline/backfills", { ...v, date_from: from.format("YYYY-MM-DD"), date_to: to.format("YYYY-MM-DD") });
      await qc.invalidateQueries({ queryKey: ["pipeline"] });
      message.success(t("backfill.submitted"));
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer title={t("run.backfill")} okText={t("common.submit")} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error ?? tables.error} />
      <Form form={form} layout="vertical" initialValues={{ with_downstream: true }} onFinish={(v) => void submit(v)}>
        <Form.Item name="range" label={t("run.bizDate")} rules={[{ required: true, message: t("backfill.enterDates") }]}>
          <DatePicker.RangePicker style={{ width: "100%" }} disabledDate={(d) => !!overview && d.format("YYYY-MM-DD") > overview.due} />
        </Form.Item>
        <Form.Item name="tasks" label={t("table.title")} rules={[{ required: true, message: t("backfill.enterTables") }]}>
          <Select
            mode="multiple"
            optionFilterProp="label"
            placeholder={t("backfill.chooseTables")}
            loading={tables.isLoading}
            options={(tables.data?.data ?? []).map((one) => ({ value: one.code, label: t("table.withLayer", { title: one.title, layer: LAYER[one.layer] }) }))}
          />
        </Form.Item>
        <Form.Item name="with_downstream" valuePropName="checked">
          <Checkbox>{t("backfill.downstream")}</Checkbox>
        </Form.Item>
        <Form.Item name="reason" label={t("common.reason")} rules={[{ required: true, whitespace: true, message: t("backfill.enterReason") }]}>
          <Input.TextArea rows={2} maxLength={500} />
        </Form.Item>
      </Form>
    </FormDrawer>
  );
}

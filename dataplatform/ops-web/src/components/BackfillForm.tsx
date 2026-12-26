"use client";

import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Checkbox, DatePicker, Form, Input, Select } from "antd";
import type { Dayjs } from "dayjs";
import { useState } from "react";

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
      message.success("补数任务已提交");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer title="补数" okText="提交" busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error ?? tables.error} />
      <Form form={form} layout="vertical" initialValues={{ with_downstream: true }} onFinish={(v) => void submit(v)}>
        <Form.Item name="range" label="业务日期" rules={[{ required: true, message: "请选择业务日期" }]}>
          <DatePicker.RangePicker style={{ width: "100%" }} disabledDate={(d) => !!overview && d.format("YYYY-MM-DD") > overview.due} />
        </Form.Item>
        <Form.Item name="tasks" label="数据表" rules={[{ required: true, message: "请选择数据表" }]}>
          <Select
            mode="multiple"
            optionFilterProp="label"
            placeholder="选择数据表"
            loading={tables.isLoading}
            options={(tables.data?.data ?? []).map((t) => ({ value: t.code, label: `${t.title}（${LAYER[t.layer]}）` }))}
          />
        </Form.Item>
        <Form.Item name="with_downstream" valuePropName="checked">
          <Checkbox>同时重新计算下游表</Checkbox>
        </Form.Item>
        <Form.Item name="reason" label="原因" rules={[{ required: true, whitespace: true, message: "请输入原因" }]}>
          <Input.TextArea rows={2} maxLength={500} />
        </Form.Item>
      </Form>
    </FormDrawer>
  );
}

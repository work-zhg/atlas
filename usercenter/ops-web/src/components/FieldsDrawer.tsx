"use client";

import { FormDrawer } from "@atlas/ui";
import { Form, Input } from "antd";
import { type ReactNode, useState } from "react";

import { t } from "@/i18n";

export interface Field<Values> {
  name: (keyof Values & string) | [keyof Values & string, ...string[]];
  label: string;
  required?: boolean;
  textarea?: boolean;
  disabled?: boolean;
  tooltip?: string;
  placeholder?: string;
  pattern?: { value: RegExp; message: string };
  input?: ReactNode;
  valueProp?: string;
}

export function FieldsDrawer<Values extends object>({
  title,
  initial,
  fields,
  okText,
  onClose,
  onSubmit,
}: {
  title: string;
  initial?: Partial<Values>;
  fields: Field<Values>[];
  okText?: string;
  onClose: () => void;
  onSubmit: (v: Values) => Promise<boolean>;
}) {
  const [form] = Form.useForm<Values>();
  const [busy, setBusy] = useState(false);
  return (
    <FormDrawer title={title} okText={okText} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <Form<Values>
        form={form}
        layout="vertical"
        initialValues={initial}
        onFinish={async (v) => {
          setBusy(true);
          const ok = await onSubmit(v);
          setBusy(false);
          if (ok) onClose();
        }}
      >
        {fields.map((f) => (
          <Form.Item<Record<string, unknown>>
            key={String(f.name)}
            name={f.name}
            label={f.label}
            tooltip={f.tooltip}
            valuePropName={f.valueProp}
            rules={[
              ...(f.required ? [{ required: true, message: t("field.enter", { label: f.label }) }] : []),
              ...(f.pattern ? [{ pattern: f.pattern.value, message: f.pattern.message }] : []),
            ]}
          >
            {f.input ?? (f.textarea ? <Input.TextArea rows={3} /> : <Input disabled={f.disabled} placeholder={f.placeholder} />)}
          </Form.Item>
        ))}
      </Form>
    </FormDrawer>
  );
}

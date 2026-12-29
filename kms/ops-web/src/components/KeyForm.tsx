"use client";

import { ErrorBox, FormDrawer, Icon } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, AutoComplete, Button, Form, Input, Select } from "antd";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { callerProblem, KEY_RE, OP_OPTIONS } from "@/lib/format";
import type { KeySummary, Op } from "@/lib/types";

import css from "./grant.module.css";

interface Values {
  code: string;
  purpose: string;
  callers: { code: string; ops: Op[] }[];
}

export function KeyForm({ initial, callers, onClose }: { initial: Pick<KeySummary, "id" | "code" | "purpose"> | null; callers: string[]; onClose: () => void }) {
  const [form] = Form.useForm<Values>();
  const qc = useQueryClient();
  const router = useRouter();
  const { message } = App.useApp();

  const save = useMutation({
    mutationFn: (v: Values) =>
      initial
        ? api.patch(`/keys/${initial.id}`, { purpose: v.purpose.trim() })
        : api.post("/keys", { code: v.code.trim(), purpose: v.purpose.trim(), callers: Object.fromEntries(v.callers.map((c) => [c.code.trim(), c.ops])) }),
    onSuccess: (k) => {
      qc.setQueryData(["key", k.id], k);
      void qc.invalidateQueries({ queryKey: ["keys"] });
      message.success(initial ? t("common.saved") : t("common.created"));
      onClose();
      if (!initial) router.push(`/keys/${k.id}`);
    },
  });

  return (
    <FormDrawer title={initial ? t("key.edit") : t("key.new")} okText={initial ? t("common.save") : t("common.create")} busy={save.isPending} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={save.error} />
      <Form form={form} layout="vertical" initialValues={initial ?? { callers: [{ code: "", ops: ["encrypt", "decrypt"] }] }} onFinish={(v) => save.mutate(v)}>
        <Form.Item
          name="code"
          label={t("key.code")}
          tooltip={t("common.cantChangeLater")}
          rules={[
            { required: true, message: t("key.enterCode") },
            { pattern: KEY_RE, message: t("key.codeRule") },
          ]}
        >
          <Input className="ops-mono" maxLength={64} disabled={!!initial} placeholder={t("key.codeExample")} />
        </Form.Item>
        <Form.Item name="purpose" label={t("key.purpose")} rules={[{ required: true, whitespace: true, message: t("key.enterPurpose") }]}>
          <Input maxLength={200} placeholder={t("key.purposeExample")} />
        </Form.Item>
        {!initial && (
          <Form.Item label={t("key.callers")} required style={{ marginBottom: 0 }}>
            <Form.List name="callers">
              {(rows, { add, remove }) => (
                <>
                  {rows.map((row) => (
                    <div key={row.key} className={css.row}>
                      <Form.Item name={[row.name, "code"]} rules={[callerRule]}>
                        <AutoComplete options={callers.map((value) => ({ value }))} filterOption placeholder={t("caller.appCode")} aria-label={t("caller.appCode")} />
                      </Form.Item>
                      <Form.Item name={[row.name, "ops"]} rules={[{ required: true, message: t("caller.enterPermissions") }]}>
                        <Select mode="multiple" options={OP_OPTIONS} placeholder={t("caller.choosePermissions")} aria-label={t("common.permissions")} />
                      </Form.Item>
                      <Button type="text" aria-label={t("caller.remove")} title={t("caller.remove")} icon={<Icon name="x" size={14} />} disabled={rows.length === 1} onClick={() => remove(row.name)} />
                    </div>
                  ))}
                  <Button icon={<Icon name="plus" size={14} />} onClick={() => add({ code: "", ops: ["encrypt", "decrypt"] })}>
                    {t("caller.addApp")}
                  </Button>
                </>
              )}
            </Form.List>
          </Form.Item>
        )}
      </Form>
    </FormDrawer>
  );
}

export const callerRule = {
  validator: (_: unknown, code: string | undefined) => {
    const problem = callerProblem((code ?? "").trim());
    return problem ? Promise.reject(new Error(problem)) : Promise.resolve();
  },
};

"use client";

import { ErrorBox, FormDrawer, Icon } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, AutoComplete, Button, Form, Input, Select } from "antd";
import { useRouter } from "next/navigation";

import { api } from "@/lib/api";
import { callerProblem, KEY_RE, OP_OPTIONS } from "@/lib/format";
import type { KeySummary, Op } from "@/lib/types";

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
      void qc.invalidateQueries({ queryKey: ["me"] });
      message.success(initial ? "已保存" : "已创建");
      onClose();
      if (!initial) router.push(`/keys/${k.id}`);
    },
  });

  return (
    <FormDrawer title={initial ? "编辑密钥" : "新建密钥"} okText={initial ? "保存" : "创建"} busy={save.isPending} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={save.error} />
      <Form form={form} layout="vertical" initialValues={initial ?? { callers: [{ code: "", ops: ["encrypt", "decrypt"] }] }} onFinish={(v) => save.mutate(v)}>
        <Form.Item
          name="code"
          label="密钥编码"
          tooltip="创建后不可修改"
          rules={[
            { required: true, message: "请输入密钥编码" },
            { pattern: KEY_RE, message: "只支持小写字母、数字、点和连字符" },
          ]}
        >
          <Input className="kms-mono" maxLength={64} disabled={!!initial} placeholder="例如：teamflow.webhook" />
        </Form.Item>
        <Form.Item name="purpose" label="用途" rules={[{ required: true, whitespace: true, message: "请输入用途" }]}>
          <Input maxLength={200} placeholder="例如：应用的 Webhook 签名密钥" />
        </Form.Item>
        {!initial && (
          <Form.Item label="授权应用" required style={{ marginBottom: 0 }}>
            <Form.List name="callers">
              {(rows, { add, remove }) => (
                <>
                  {rows.map((row) => (
                    <div key={row.key} className="kms-grant">
                      <Form.Item name={[row.name, "code"]} rules={[callerRule]}>
                        <AutoComplete options={callers.map((value) => ({ value }))} filterOption placeholder="应用编码" aria-label="应用编码" />
                      </Form.Item>
                      <Form.Item name={[row.name, "ops"]} rules={[{ required: true, message: "请选择权限" }]}>
                        <Select mode="multiple" options={OP_OPTIONS} placeholder="选择权限" aria-label="权限" />
                      </Form.Item>
                      <Button type="text" aria-label="移除应用" title="移除应用" icon={<Icon name="x" size={14} />} disabled={rows.length === 1} onClick={() => remove(row.name)} />
                    </div>
                  ))}
                  <Button icon={<Icon name="plus" size={14} />} onClick={() => add({ code: "", ops: ["encrypt", "decrypt"] })}>
                    添加应用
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

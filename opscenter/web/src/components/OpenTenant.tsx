"use client";

import { api, CopyAll, OnceBox, type Quota, QuotaEditor, quotasBody } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Collapse, Form, Input, InputNumber, Modal, Select } from "antd";
import { useState } from "react";

import { type SetupSelection, SetupSwitches, useSetupItems } from "@/components/setup";
import { useApps, useDefaultQuotas } from "@/lib/hooks";
import type { OpenResult } from "@/lib/types";

interface OpenForm {
  code: string;
  name: string;
  admin_account: string;
  admin_name: string;
  admin_email: string;
  max_users?: number | null;
  expires_on?: string;
  blocked_apps: string[];
}

export function OpenTenant({ onClose, onOpened }: { onClose: () => void; onOpened: (id: string) => void }) {
  const qc = useQueryClient();
  const [form] = Form.useForm<OpenForm>();
  const apps = useApps();
  const quotas = useDefaultQuotas();
  const setupItems = useSetupItems();
  const [custom, setCustom] = useState<Record<string, Quota>>({});
  const [setup, setSetup] = useState<SetupSelection>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<OpenResult | null>(null);

  async function submit(v: OpenForm) {
    setBusy(true);
    setError(null);
    try {
      const out = await api.post("/tenants", {
        code: v.code,
        name: v.name,
        admin: { account: v.admin_account, name: v.admin_name, email: v.admin_email },
        max_users: v.max_users || null,
        expires_at: v.expires_on ? new Date(`${v.expires_on}T23:59:59`).toISOString() : null,
        blocked_apps: v.blocked_apps ?? [],
        quotas: quotasBody(custom),
        setup,
      });
      await qc.invalidateQueries({ queryKey: ["tenants"] });
      if (out.tenant) setResult(out);
      else setError(new ApiError(502, "TENANT_NOT_READY", out.message ?? "企业创建未完成，系统将自动重试"));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (result?.tenant) return <Opened result={result} loginUrl={`${apps.ucOrigin}/login`} onDone={() => onOpened(result.tenant!.id)} />;

  return (
    <FormDrawer title="开通企业" okText="开通" width={680} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error} />
      <Form<OpenForm> form={form} layout="vertical" initialValues={{ blocked_apps: [] }} onFinish={(v) => void submit(v)}>
        <div className="ops-cols-2">
          <Form.Item name="name" label="企业名称" rules={[{ required: true, whitespace: true, message: "请输入企业名称" }]}>
            <Input placeholder="例如：北辰制造" />
          </Form.Item>
          <Form.Item
            name="code"
            label="企业代码"
            tooltip="用户登录时输入，创建后不能修改"
            rules={[{ required: true, pattern: /^[a-z][a-z0-9-]{1,31}$/, message: "2–32 位小写字母、数字或 -，以字母开头" }]}
          >
            <Input placeholder="例如：beichen" />
          </Form.Item>
        </div>
        <div className="ops-section">管理员</div>
        <div className="ops-cols-3">
          <Form.Item name="admin_name" label="姓名" rules={[{ required: true, message: "请输入姓名" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="admin_account" label="账号" rules={[{ required: true, message: "请输入账号" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="admin_email" label="邮箱" rules={[{ required: true, type: "email", message: "请输入邮箱" }]}>
            <Input />
          </Form.Item>
        </div>
        <div className="ops-section">有效期与人数</div>
        <div className="ops-cols-2">
          <Form.Item name="expires_on" label="到期日期" extra="留空为长期有效">
            <Input type="date" />
          </Form.Item>
          <Form.Item name="max_users" label="人数上限">
            <InputNumber min={1} style={{ width: "100%" }} placeholder="留空为不限" />
          </Form.Item>
        </div>
        <Collapse
          ghost
          items={[
            {
              key: "more",
              label: "应用、配额与初始化内容",
              forceRender: true,
              children: (
                <>
                  {apps.optional.length > 0 && (
                    <Form.Item name="blocked_apps" label="停用的应用">
                      <Select
                        mode="multiple"
                        allowClear
                        optionFilterProp="label"
                        placeholder="不选则全部可用"
                        options={apps.optional.map((a) => ({ value: a.code!, label: a.name }))}
                      />
                    </Form.Item>
                  )}
                  <Form.Item label="配额">
                    <ErrorBox error={quotas.error} />
                    {quotas.systems.map((s) => (
                      <QuotaEditor
                        key={s.code}
                        system={s}
                        defaults={quotas.data?.[s.code]}
                        value={custom[s.code]}
                        onChange={(q) => setCustom(({ [s.code]: _, ...rest }) => (q ? { ...rest, [s.code]: q } : rest))}
                      />
                    ))}
                  </Form.Item>
                  <Form.Item label="初始化内容">
                    <ErrorBox error={setupItems.error} />
                    {setupItems.data && (
                      <SetupSwitches items={setupItems.data.items} unavailable={setupItems.data.unavailable} value={setup} onChange={setSetup} />
                    )}
                  </Form.Item>
                </>
              ),
            },
          ]}
        />
      </Form>
    </FormDrawer>
  );
}

function Opened({ result, loginUrl, onDone }: { result: OpenResult; loginUrl: string; onDone: () => void }) {
  const rows: [string, string][] = [
    ["登录地址", loginUrl],
    ["企业代码", result.tenant!.code],
    ["管理员账号", result.admin?.account ?? ""],
  ];
  if (result.temp_password) rows.push(["临时密码", result.temp_password]);
  return (
    <Modal
      open
      title="企业已创建"
      maskClosable={false}
      onCancel={onDone}
      footer={
        <>
          <CopyAll rows={rows} />
          <Button type="primary" onClick={onDone}>
            完成
          </Button>
        </>
      }
    >
      <OnceBox rows={rows} warn="关闭后无法再次查看临时密码" />
    </Modal>
  );
}

"use client";

import { api, CopyAll, OnceBox, type Quota, QuotaEditor, quotasBody } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Collapse, Form, Input, InputNumber, Modal, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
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
      else setError(new ApiError(502, "TENANT_NOT_READY", out.message ?? t("open.unfinished")));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (result?.tenant) return <Opened result={result} loginUrl={`${apps.ucOrigin}/login`} onDone={() => onOpened(result.tenant!.id)} />;

  return (
    <FormDrawer title={t("tenant.new")} okText={t("open.ok")} width={680} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error} />
      <Form<OpenForm> form={form} layout="vertical" initialValues={{ blocked_apps: [] }} onFinish={(v) => void submit(v)}>
        <div className="ops-cols-2">
          <Form.Item name="name" label={t("open.name")} rules={[{ required: true, whitespace: true, message: t("open.enterName") }]}>
            <Input placeholder={t("open.nameExample")} />
          </Form.Item>
          <Form.Item
            name="code"
            label={t("common.organizationCode")}
            tooltip={t("open.codeNote")}
            rules={[{ required: true, pattern: /^[a-z][a-z0-9-]{1,31}$/, message: t("open.codeRule") }]}
          >
            <Input placeholder={t("open.codeExample")} />
          </Form.Item>
        </div>
        <div className="ops-section">{t("open.admin")}</div>
        <div className="ops-cols-3">
          <Form.Item name="admin_name" label={t("open.adminName")} rules={[{ required: true, message: t("open.enterAdminName") }]}>
            <Input />
          </Form.Item>
          <Form.Item name="admin_account" label={t("common.account")} rules={[{ required: true, message: t("open.enterAccount") }]}>
            <Input />
          </Form.Item>
          <Form.Item name="admin_email" label={t("common.email")} rules={[{ required: true, type: "email", message: t("open.enterEmail") }]}>
            <Input />
          </Form.Item>
        </div>
        <div className="ops-section">{t("open.termAndSeats")}</div>
        <div className="ops-cols-2">
          <Form.Item name="expires_on" label={t("tenant.expiresOn")} extra={t("open.noExpiry")}>
            <Input type="date" />
          </Form.Item>
          <Form.Item name="max_users" label={t("open.seats")}>
            <InputNumber min={1} style={{ width: "100%" }} placeholder={t("open.noLimit")} />
          </Form.Item>
        </div>
        <Collapse
          ghost
          items={[
            {
              key: "more",
              label: t("open.appsAndSetup"),
              forceRender: true,
              children: (
                <>
                  {apps.optional.length > 0 && (
                    <Form.Item name="blocked_apps" label={t("open.disabledApps")}>
                      <Select
                        mode="multiple"
                        allowClear
                        optionFilterProp="label"
                        placeholder={t("open.allApps")}
                        options={apps.optional.map((a) => ({ value: a.code!, label: a.name }))}
                      />
                    </Form.Item>
                  )}
                  <Form.Item label={t("tenant.quota")}>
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
                  <Form.Item label={t("open.setup")}>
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
    [t("open.loginUrl"), loginUrl],
    [t("common.organizationCode"), result.tenant!.code],
    [t("signup.admin"), result.admin?.account ?? ""],
  ];
  if (result.temp_password) rows.push([t("open.tempPassword"), result.temp_password]);
  return (
    <Modal
      open
      title={t("open.done")}
      maskClosable={false}
      onCancel={onDone}
      footer={
        <>
          <CopyAll rows={rows} />
          <Button type="primary" onClick={onDone}>
            {t("open.finish")}
          </Button>
        </>
      }
    >
      <OnceBox rows={rows} warn={t("open.tempOnce")} />
    </Modal>
  );
}

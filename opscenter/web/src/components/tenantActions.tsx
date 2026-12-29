"use client";

import { api, day, NO_OWNER, NO_WRITE, OnceBox, type Tenant } from "@atlas/ops-ui";
import { ErrorBox, errorText, FormDrawer, type RowAction } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, InputNumber, Modal } from "antd";
import { useState } from "react";

import { t } from "@/i18n";

const NO_SYSTEM = t("tenant.notForPlatform");
const BUSY = t("tenant.busy");

export function useTenantActions(admin: boolean, owner: boolean) {
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const [editing, setEditing] = useState<Tenant | null>(null);
  const [suspending, setSuspending] = useState<Tenant | null>(null);
  const [closing, setClosing] = useState<Tenant | null>(null);
  const [secret, setSecret] = useState<{ tenant: Tenant; temp: string } | null>(null);

  const refresh = (t: Tenant) =>
    Promise.all([qc.invalidateQueries({ queryKey: ["tenants"] }), qc.invalidateQueries({ queryKey: ["tenant", t.id] })]);

  async function run(t: Tenant, fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      message.success(ok);
      await refresh(t);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    }
  }

  const reissue = (tenant: Tenant) =>
    modal.confirm({
      title: t("tenant.confirmReset", { name: tenant.name }),
      content: t("tenant.resetEffect"),
      okText: t("common.reset"),
      onOk: async () => {
        try {
          const out = await api.post(`/tenants/${tenant.id}/admin-password`);
          setSecret({ tenant, temp: out.temp_password });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  function items(tenant: Tenant): (RowAction | false)[] {
    if (tenant.status === "closed") return [];
    const busy = !!tenant.operation;
    const block = (allowed: boolean, tip: string, notSystem = false) =>
      !allowed ? tip : notSystem && tenant.is_system ? NO_SYSTEM : busy ? BUSY : undefined;
    const write = block(admin, NO_WRITE);
    const stop = block(admin, NO_WRITE, true);
    const close = block(owner, NO_OWNER, true);
    return [
      { key: "edit", label: t("common.edit"), primary: true, disabled: !admin, hint: admin ? undefined : NO_WRITE, onClick: () => setEditing(tenant) },
      tenant.status === "active" &&
        tenant.source !== "SIGNUP" && { key: "reissue", label: t("tenant.resetAdmin"), disabled: !owner, hint: owner ? undefined : NO_OWNER, onClick: () => reissue(tenant) },
      tenant.status === "suspended" && {
        key: "resume",
        label: t("tenant.resume"),
        disabled: !!write,
        hint: write,
        onClick: () => void run(tenant, () => api.post(`/tenants/${tenant.id}/resume`), t("tenant.resuming")),
      },
      tenant.status === "active" && { key: "suspend", label: t("common.disable"), danger: true, disabled: !!stop, hint: stop, onClick: () => setSuspending(tenant) },
      tenant.status === "suspended" && { key: "close", label: t("tenant.close"), danger: true, disabled: !!close, hint: close, onClick: () => setClosing(tenant) },
    ];
  }

  const element = (
    <>
      {editing && <EditTenant tenant={editing} onClose={() => setEditing(null)} onSaved={() => refresh(editing)} />}
      {suspending && (
        <ConfirmText
          title={t("common.confirmDisable", { name: suspending.name })}
          content={t("tenant.disableEffect")}
          label={t("tenant.disabledReason")}
          okText={t("common.disable")}
          onClose={() => setSuspending(null)}
          onOk={(reason) => run(suspending, () => api.post(`/tenants/${suspending.id}/suspend`, { reason: reason || null }), t("tenant.disabling"))}
        />
      )}
      {closing && (
        <ConfirmText
          title={t("tenant.confirmClose", { name: closing.name })}
          content={t("tenant.closeEffect")}
          label={t("tenant.typeCode", { code: closing.code })}
          expect={closing.code}
          okText={t("tenant.close")}
          onClose={() => setClosing(null)}
          onOk={(code) => run(closing, () => api.post(`/tenants/${closing.id}/close`, { confirm_code: code }), t("tenant.closing"))}
        />
      )}
      {secret && (
        <Modal
          open
          title={t("tenant.resetDone")}
          maskClosable={false}
          onCancel={() => setSecret(null)}
          footer={
            <Button type="primary" onClick={() => setSecret(null)}>
              {t("open.finish")}
            </Button>
          }
        >
          <OnceBox
            rows={[
              [t("common.organizationCode"), secret.tenant.code],
              [t("open.tempPassword"), secret.temp],
            ]}
          />
        </Modal>
      )}
    </>
  );

  return { items, element };
}

function ConfirmText({
  title,
  content,
  label,
  expect,
  okText,
  onClose,
  onOk,
}: {
  title: string;
  content: string;
  label: string;
  expect?: string;
  okText: string;
  onClose: () => void;
  onOk: (text: string) => Promise<boolean>;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={title}
      okText={okText}
      okButtonProps={{ danger: true, disabled: expect !== undefined && text.trim() !== expect }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={async () => {
        setBusy(true);
        if (await onOk(text.trim())) onClose();
        setBusy(false);
      }}
    >
      <p>{content}</p>
      <Form layout="vertical">
        <Form.Item label={label}>
          <Input value={text} maxLength={200} onChange={(e) => setText(e.target.value)} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

interface EditForm {
  name: string;
  max_users?: number | null;
  expires_on?: string;
}

function EditTenant({ tenant, onClose, onSaved }: { tenant: Tenant; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const [form] = Form.useForm<EditForm>();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(v: EditForm) {
    setBusy(true);
    try {
      await api.patch(`/tenants/${tenant.id}`, {
        name: v.name,
        max_users: v.max_users || null,
        expires_at: v.expires_on ? new Date(`${v.expires_on}T23:59:59`).toISOString() : null,
      });
      await onSaved();
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer title={t("tenant.edit")} width={480} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error} />
      <Form<EditForm>
        form={form}
        layout="vertical"
        initialValues={{ name: tenant.name, max_users: tenant.max_users, expires_on: tenant.expires_at ? day(tenant.expires_at) : undefined }}
        onFinish={(v) => void submit(v)}
      >
        <Form.Item label={t("common.organizationCode")}>
          <span className="ops-mono">{tenant.code}</span>
        </Form.Item>
        <Form.Item name="name" label={t("open.name")} rules={[{ required: true, whitespace: true, message: t("open.enterName") }]}>
          <Input />
        </Form.Item>
        <Form.Item name="max_users" label={t("open.seats")}>
          <InputNumber min={1} style={{ width: "100%" }} placeholder={t("open.noLimit")} />
        </Form.Item>
        <Form.Item name="expires_on" label={t("tenant.expiresOn")} extra={t("open.noExpiry")}>
          <Input type="date" />
        </Form.Item>
      </Form>
    </FormDrawer>
  );
}

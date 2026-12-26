"use client";

import { api, day, NO_OWNER, NO_WRITE, OnceBox, type Tenant } from "@atlas/ops-ui";
import { ErrorBox, errorText, FormDrawer, type RowAction } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, InputNumber, Modal } from "antd";
import { useState } from "react";

const NO_SYSTEM = "平台企业不支持此操作";
const BUSY = "有进行中的操作";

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

  const reissue = (t: Tenant) =>
    modal.confirm({
      title: `重置「${t.name}」的管理员密码？`,
      content: "原临时密码立即失效。管理员已登录过的企业不能重置。",
      okText: "重置",
      onOk: async () => {
        try {
          const out = await api.post(`/tenants/${t.id}/admin-password`);
          setSecret({ tenant: t, temp: out.temp_password });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  function items(t: Tenant): (RowAction | false)[] {
    if (t.status === "closed") return [];
    const busy = !!t.operation;
    const block = (allowed: boolean, tip: string, notSystem = false) =>
      !allowed ? tip : notSystem && t.is_system ? NO_SYSTEM : busy ? BUSY : undefined;
    const write = block(admin, NO_WRITE);
    const stop = block(admin, NO_WRITE, true);
    const close = block(owner, NO_OWNER, true);
    return [
      { key: "edit", label: "编辑", primary: true, disabled: !admin, hint: admin ? undefined : NO_WRITE, onClick: () => setEditing(t) },
      t.status === "active" &&
        t.source !== "SIGNUP" && { key: "reissue", label: "重置管理员密码", disabled: !owner, hint: owner ? undefined : NO_OWNER, onClick: () => reissue(t) },
      t.status === "suspended" && {
        key: "resume",
        label: "恢复",
        disabled: !!write,
        hint: write,
        onClick: () => void run(t, () => api.post(`/tenants/${t.id}/resume`), "正在恢复"),
      },
      t.status === "active" && { key: "suspend", label: "停用", danger: true, disabled: !!stop, hint: stop, onClick: () => setSuspending(t) },
      t.status === "suspended" && { key: "close", label: "关闭企业", danger: true, disabled: !!close, hint: close, onClick: () => setClosing(t) },
    ];
  }

  const element = (
    <>
      {editing && <EditTenant tenant={editing} onClose={() => setEditing(null)} onSaved={() => refresh(editing)} />}
      {suspending && (
        <ConfirmText
          title={`停用「${suspending.name}」？`}
          content="停用后，该企业的全部用户不能登录，数据保留。"
          label="停用原因"
          okText="停用"
          onClose={() => setSuspending(null)}
          onOk={(reason) => run(suspending, () => api.post(`/tenants/${suspending.id}/suspend`, { reason: reason || null }), "正在停用")}
        />
      )}
      {closing && (
        <ConfirmText
          title={`关闭「${closing.name}」？`}
          content="关闭后，企业的全部数据会被删除，不能恢复，企业代码不能再次使用。"
          label={`输入企业代码 ${closing.code} 确认`}
          expect={closing.code}
          okText="关闭企业"
          onClose={() => setClosing(null)}
          onOk={(code) => run(closing, () => api.post(`/tenants/${closing.id}/close`, { confirm_code: code }), "正在关闭")}
        />
      )}
      {secret && (
        <Modal
          open
          title="管理员密码已重置"
          maskClosable={false}
          onCancel={() => setSecret(null)}
          footer={
            <Button type="primary" onClick={() => setSecret(null)}>
              完成
            </Button>
          }
        >
          <OnceBox
            rows={[
              ["企业代码", secret.tenant.code],
              ["临时密码", secret.temp],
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
    <FormDrawer title="编辑企业" width={480} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error} />
      <Form<EditForm>
        form={form}
        layout="vertical"
        initialValues={{ name: tenant.name, max_users: tenant.max_users, expires_on: tenant.expires_at ? day(tenant.expires_at) : undefined }}
        onFinish={(v) => void submit(v)}
      >
        <Form.Item label="企业代码">
          <span className="ops-mono">{tenant.code}</span>
        </Form.Item>
        <Form.Item name="name" label="企业名称" rules={[{ required: true, whitespace: true, message: "请输入企业名称" }]}>
          <Input />
        </Form.Item>
        <Form.Item name="max_users" label="人数上限">
          <InputNumber min={1} style={{ width: "100%" }} placeholder="留空为不限" />
        </Form.Item>
        <Form.Item name="expires_on" label="到期日期" extra="留空为长期有效">
          <Input type="date" />
        </Form.Item>
      </Form>
    </FormDrawer>
  );
}

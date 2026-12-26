"use client";

import { dateTime, NO_WRITE, useAccess } from "@atlas/ops-ui";
import { DataTable, ErrorBox, errorText, FormDrawer, Icon, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, Skeleton, Tag } from "antd";
import { useState } from "react";

import { agent, SYSTEM } from "@/lib/api";
import type { SandboxTemplate } from "@/lib/types";

type Shown = SandboxTemplate & { drifted?: boolean | null };

const pending = (t: SandboxTemplate) => t.published_version !== t.version;

function VersionTags({ t }: { t: Shown }) {
  return (
    <span className="ops-tags">
      {t.published_version === null ? <Tag>未发布</Tag> : <Tag color="success">v{t.published_version}</Tag>}
      {t.published_version !== null && pending(t) && <Tag color="warning">v{t.version} 待发布</Tag>}
      {t.drifted && <Tag color="error">配置不一致</Tag>}
    </span>
  );
}

function usePublish() {
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  return (t: SandboxTemplate) =>
    modal.confirm({
      title: `发布「${t.code}」v${t.version}？`,
      content: "发布后，新建的沙箱将使用该版本。",
      okText: "发布",
      onOk: async () => {
        try {
          await agent.post(`/sandbox-templates/${t.code}/publish`);
          message.success(`已发布 v${t.version}`);
        } catch (e) {
          message.error(errorText(e));
        }
        await Promise.all([qc.invalidateQueries({ queryKey: ["templates"] }), qc.invalidateQueries({ queryKey: ["template", t.code] })]);
      },
    });
}

export default function TemplatesPage() {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(SYSTEM));
  const hint = admin ? undefined : NO_WRITE;
  const q = useQuery({ queryKey: ["templates"], queryFn: () => agent.get("/sandbox-templates") });
  const publish = usePublish();
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  return (
    <>
      <PageHead
        title="沙箱模板"
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setCreating(true)}>
            新建模板
          </Button>
        }
      />
      <DataTable<SandboxTemplate>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="code"
        loading={q.isLoading}
        dataSource={q.data}
        empty="暂无模板"
        onOpen={(t) => setOpen(t.code)}
        columns={[
          { title: "模板", minWidth: 240, render: (_, t) => <NameCell name={t.description || t.code} sub={t.description ? t.code : undefined} mono /> },
          { title: "线上版本", width: 240, render: (_, t) => <VersionTags t={t} /> },
          { title: "发布时间", width: 180, render: (_, t) => dateTime(t.published_at) },
          {
            title: "操作",
            width: 130,
            render: (_, t) => (
              <RowActions
                items={[
                  { key: "edit", label: admin ? "编辑" : "查看", primary: true, onClick: () => setOpen(t.code) },
                  pending(t) && { key: "publish", label: "发布", primary: true, disabled: !admin, hint, onClick: () => publish(t) },
                ]}
              />
            ),
          },
        ]}
      />
      {creating && <CreateDrawer onClose={() => setCreating(false)} onCreated={setOpen} />}
      {open && <EditDrawer code={open} admin={admin} onPublish={publish} onClose={() => setOpen(null)} />}
    </>
  );
}

const yaml = (
  <Form.Item name="yaml" label="模板内容（YAML）" rules={[{ required: true, message: "请输入模板内容" }]}>
    <Input.TextArea rows={22} className="ops-mono" spellCheck={false} />
  </Form.Item>
);

function CreateDrawer({ onClose, onCreated }: { onClose: () => void; onCreated: (code: string) => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<{ code: string; server: string; description?: string; yaml: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <FormDrawer title="新建模板" width={780} okText="新建" busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error} />
      <Form
        form={form}
        layout="vertical"
        initialValues={{ server: "opensandbox-sbx" }}
        onFinish={async (v) => {
          setBusy(true);
          try {
            await agent.post("/sandbox-templates", v);
            await qc.invalidateQueries({ queryKey: ["templates"] });
            message.success("已新建，发布后生效");
            onClose();
            onCreated(v.code);
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        <Form.Item name="description" label="名称">
          <Input />
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item name="code" label="编码" rules={[{ required: true, message: "请输入编码" }]}>
            <Input className="ops-mono" placeholder="例如：sbx-gpu" />
          </Form.Item>
          <Form.Item name="server" label="OpenSandbox 实例" rules={[{ required: true, message: "请输入实例" }]}>
            <Input className="ops-mono" />
          </Form.Item>
        </div>
        {yaml}
      </Form>
    </FormDrawer>
  );
}

function EditDrawer({ code, admin, onPublish, onClose }: { code: string; admin: boolean; onPublish: (t: SandboxTemplate) => void; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const q = useQuery({ queryKey: ["template", code], queryFn: () => agent.get(`/sandbox-templates/${code}`) });
  const [form] = Form.useForm<{ description: string; yaml: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const t = q.data;
  const hint = admin ? undefined : NO_WRITE;

  async function save(v: { description: string; yaml: string }) {
    setBusy(true);
    setError(null);
    try {
      await agent.put(`/sandbox-templates/${code}`, v);
      await Promise.all([qc.invalidateQueries({ queryKey: ["templates"] }), qc.invalidateQueries({ queryKey: ["template", code] })]);
      message.success("已保存，发布后生效");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={
        <span className="ops-row">
          {code}
          {t && <VersionTags t={t} />}
        </span>
      }
      width={780}
      busy={busy}
      disabled={!admin || !t}
      hint={hint}
      onClose={onClose}
      onSubmit={() => form.submit()}
      extra={
        t &&
        (pending(t) || t.drifted) && (
          <Button disabled={!admin} title={hint} onClick={() => onPublish(t)}>
            发布 v{t.version}
          </Button>
        )
      }
    >
      <ErrorBox error={q.error ?? error} />
      {t?.drifted && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={`集群中的配置与 v${t.published_version} 不一致，重新发布后恢复`}
        />
      )}
      {!t && !q.error && <Skeleton active />}
      {t && (
        <Form key={t.version} form={form} layout="vertical" disabled={!admin} initialValues={{ description: t.description, yaml: t.yaml }} onFinish={(v) => void save(v)}>
          <div className="ops-cols-2">
            <Form.Item name="description" label="名称">
              <Input />
            </Form.Item>
            <Form.Item label="OpenSandbox 实例">
              <Input className="ops-mono" disabled value={t.server} />
            </Form.Item>
          </div>
          {yaml}
        </Form>
      )}
    </FormDrawer>
  );
}

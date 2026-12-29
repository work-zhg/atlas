"use client";

import { dateTime, NO_WRITE, useAccess } from "@atlas/ops-ui";
import { DataTable, ErrorBox, errorText, FormDrawer, Icon, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, Skeleton, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { agent, SYSTEM } from "@/lib/api";
import type { SandboxTemplate } from "@/lib/types";

type Shown = SandboxTemplate & { drifted?: boolean | null };

const pending = (t: SandboxTemplate) => t.published_version !== t.version;

function VersionTags({ t: one }: { t: Shown }) {
  return (
    <span className="ops-tags">
      {one.published_version === null ? <Tag>{t("template.notPublished")}</Tag> : <Tag color="success">v{one.published_version}</Tag>}
      {one.published_version !== null && pending(one) && <Tag color="warning">{t("template.toPublish", { version: one.version })}</Tag>}
      {one.drifted && <Tag color="error">{t("template.drifted")}</Tag>}
    </span>
  );
}

function usePublish() {
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  return (sandboxTemplate: SandboxTemplate) =>
    modal.confirm({
      title: t("template.confirmPublish", { code: sandboxTemplate.code, version: sandboxTemplate.version }),
      content: t("template.publishEffect"),
      okText: t("common.publish"),
      onOk: async () => {
        try {
          await agent.post(`/sandbox-templates/${sandboxTemplate.code}/publish`);
          message.success(t("template.published", { version: sandboxTemplate.version }));
        } catch (e) {
          message.error(errorText(e));
        }
        await Promise.all([qc.invalidateQueries({ queryKey: ["templates"] }), qc.invalidateQueries({ queryKey: ["template", sandboxTemplate.code] })]);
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
        title={t("template.title")}
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setCreating(true)}>
            {t("template.new")}
          </Button>
        }
      />
      <DataTable<SandboxTemplate>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="code"
        loading={q.isLoading}
        dataSource={q.data}
        empty={t("template.none")}
        onOpen={(t) => setOpen(t.code)}
        columns={[
          { title: t("template.name"), minWidth: 240, render: (_, t) => <NameCell name={t.description || t.code} sub={t.description ? t.code : undefined} mono /> },
          { title: t("template.live"), width: 240, render: (_, t) => <VersionTags t={t} /> },
          { title: t("template.publishedAt"), width: 180, render: (_, t) => dateTime(t.published_at) },
          {
            title: t("common.actions"),
            width: 130,
            render: (_, one) => (
              <RowActions
                items={[
                  { key: "edit", label: admin ? t("common.edit") : t("common.view"), primary: true, onClick: () => setOpen(one.code) },
                  pending(one) && { key: "publish", label: t("common.publish"), primary: true, disabled: !admin, hint, onClick: () => publish(one) },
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
  <Form.Item name="yaml" label={t("template.body")} rules={[{ required: true, message: t("template.enterBody") }]}>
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
    <FormDrawer title={t("template.new")} width={780} okText={t("common.new")} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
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
            message.success(t("template.created"));
            onClose();
            onCreated(v.code);
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        <Form.Item name="description" label={t("common.name")}>
          <Input />
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item name="code" label={t("template.code")} rules={[{ required: true, message: t("template.enterCode") }]}>
            <Input className="ops-mono" placeholder={t("template.codeExample")} />
          </Form.Item>
          <Form.Item name="server" label={t("template.instance")} rules={[{ required: true, message: t("template.enterInstance") }]}>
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
  const one = q.data;
  const hint = admin ? undefined : NO_WRITE;

  async function save(v: { description: string; yaml: string }) {
    setBusy(true);
    setError(null);
    try {
      await agent.put(`/sandbox-templates/${code}`, v);
      await Promise.all([qc.invalidateQueries({ queryKey: ["templates"] }), qc.invalidateQueries({ queryKey: ["template", code] })]);
      message.success(t("template.saved"));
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
          {one && <VersionTags t={one} />}
        </span>
      }
      width={780}
      busy={busy}
      disabled={!admin || !one}
      hint={hint}
      onClose={onClose}
      onSubmit={() => form.submit()}
      extra={
        one &&
        (pending(one) || one.drifted) && (
          <Button disabled={!admin} title={hint} onClick={() => onPublish(one)}>
            {t("template.publishVersion", { version: one.version })}
          </Button>
        )
      }
    >
      <ErrorBox error={q.error ?? error} />
      {one?.drifted && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={t("template.driftedNote", { version: one.published_version })}
        />
      )}
      {!one && !q.error && <Skeleton active />}
      {one && (
        <Form key={one.version} form={form} layout="vertical" disabled={!admin} initialValues={{ description: one.description, yaml: one.yaml }} onFinish={(v) => void save(v)}>
          <div className="ops-cols-2">
            <Form.Item name="description" label={t("common.name")}>
              <Input />
            </Form.Item>
            <Form.Item label={t("template.instance")}>
              <Input className="ops-mono" disabled value={one.server} />
            </Form.Item>
          </div>
          {yaml}
        </Form>
      )}
    </FormDrawer>
  );
}

"use client";

import { day, NO_WRITE, useAccess } from "@atlas/ops-ui";
import { DataTable, ErrorBox, FormDrawer, Icon, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Select, Switch, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { memory, SYSTEM } from "@/lib/api";
import type { MemoryScope } from "@/lib/types";

const KEY = ["scopes"];

export default function ScopesPage() {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(SYSTEM));
  const hint = admin ? undefined : NO_WRITE;
  const q = useQuery({ queryKey: KEY, queryFn: () => memory.get("/scopes") });
  const [edit, setEdit] = useState<MemoryScope | "new" | null>(null);

  return (
    <>
      <PageHead
        title={t("scope.title")}
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setEdit("new")}>
            {t("scope.new")}
          </Button>
        }
      />
      <DataTable<MemoryScope>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="code"
        loading={q.isLoading}
        dataSource={q.data?.data}
        empty={t("scope.none")}
        onOpen={setEdit}
        columns={[
          { title: t("scope.name"), minWidth: 220, render: (_, s) => <NameCell name={s.description || s.code} sub={s.description ? s.code : undefined} mono /> },
          {
            title: t("scope.dimensions"),
            minWidth: 180,
            render: (_, s) => (
              <span className="ops-tags">
                {s.key_fields.map((f) => (
                  <Tag key={f} className="ops-mono">
                    {f}
                  </Tag>
                ))}
              </span>
            ),
          },
          { title: t("scope.check"), width: 220, render: (_, s) => (s.check_permission ? s.data_code || t("scope.on") : t("scope.off")) },
          { title: t("scope.updatedOn"), width: 130, render: (_, s) => day(s.updated_at) },
          {
            title: t("common.actions"),
            width: 80,
            render: (_, s) => <RowActions items={[{ key: "edit", label: admin ? t("common.edit") : t("common.view"), primary: true, onClick: () => setEdit(s) }]} />,
          },
        ]}
      />
      {edit && <ScopeDrawer scope={edit === "new" ? null : edit} admin={admin} onClose={() => setEdit(null)} />}
    </>
  );
}

interface ScopeForm {
  code: string;
  description?: string;
  key_fields: string[];
  check_permission: boolean;
  data_code?: string | null;
}

function ScopeDrawer({ scope, admin, onClose }: { scope: MemoryScope | null; admin: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<ScopeForm>();
  const checking = Form.useWatch("check_permission", form) ?? scope?.check_permission;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(v: ScopeForm) {
    const body = { description: v.description ?? "", check_permission: v.check_permission, data_code: v.data_code || null };
    setBusy(true);
    try {
      if (scope) await memory.patch(`/scopes/${scope.code}`, body);
      else await memory.post("/scopes", { ...body, code: v.code, key_fields: v.key_fields });
      await qc.invalidateQueries({ queryKey: KEY });
      message.success(t("common.saved"));
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={scope ? t("scope.edit") : t("scope.new")}
      busy={busy}
      disabled={!admin}
      hint={admin ? undefined : NO_WRITE}
      onClose={onClose}
      onSubmit={() => form.submit()}
    >
      <ErrorBox error={error} />
      <Form form={form} layout="vertical" disabled={!admin} initialValues={scope ?? { check_permission: false, key_fields: [] }} onFinish={(v) => void submit(v)}>
        <div className="ops-cols-2">
          <Form.Item name="description" label={t("common.name")}>
            <Input />
          </Form.Item>
          <Form.Item name="code" label={t("scope.code")} rules={[{ required: true, message: t("scope.enterCode") }]}>
            <Input className="ops-mono" disabled={!admin || !!scope} placeholder={t("scope.codeExample")} />
          </Form.Item>
        </div>
        <Form.Item name="key_fields" label={t("scope.dimensions")} tooltip={t("common.cantChangeLater")} rules={[{ required: true, message: t("scope.enterDimensions") }]}>
          <Select mode="tags" open={false} suffixIcon={null} disabled={!admin || !!scope} tokenSeparators={[",", "，", " "]} placeholder={t("scope.dimensionsHint")} />
        </Form.Item>
        <Form.Item name="check_permission" label={t("scope.checkSwitch")} valuePropName="checked">
          <Switch />
        </Form.Item>
        {checking && (
          <Form.Item name="data_code" label={t("scope.dataType")} tooltip={t("scope.dataTypeHint")}>
            <Input className="ops-mono" placeholder={t("scope.generated")} />
          </Form.Item>
        )}
      </Form>
    </FormDrawer>
  );
}

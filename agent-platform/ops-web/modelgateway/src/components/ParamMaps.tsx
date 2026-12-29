"use client";

import { day } from "@atlas/ops-ui";
import { DataTable, ErrorBox, FormDrawer, Icon, LOCAL_PAGING, NameCell, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Collapse, Drawer, Form, Input, Select, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { CATALOG, gateway, useAct, useCan, useCatalog } from "@/lib/api";
import type { ParamCatalog, ParamStyle } from "@/lib/types";

export function ParamMaps({ onClose }: { onClose: () => void }) {
  const can = useCan();
  const act = useAct(CATALOG);
  const { modal } = App.useApp();
  const q = useCatalog();
  const styles = q.data?.styles ?? [];
  const [editing, setEditing] = useState<{ style?: ParamStyle } | null>(null);

  const remove = (s: ParamStyle) =>
    modal.confirm({
      title: t("paramMap.confirmDelete", { name: s.name }),
      content: t("paramMap.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => act(() => gateway.del(`/param-styles/${s.code}`), t("common.deleted")),
    });

  return (
    <Drawer
      open
      width={820}
      title={t("market.paramMaps")}
      onClose={onClose}
      extra={
        <Button icon={<Icon name="plus" size={14} />} disabled={!can.write || !q.data} title={can.writeHint} onClick={() => setEditing({})}>
          {t("paramMap.new")}
        </Button>
      }
    >
      <DataTable<ParamStyle>
        inset
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="code"
        loading={q.isLoading}
        dataSource={styles}
        pagination={LOCAL_PAGING}
        empty={t("paramMap.empty")}
        onOpen={(style) => setEditing({ style })}
        columns={[
          { title: t("paramMap.mapping"), minWidth: 200, render: (_, s) => <NameCell name={s.name} sub={s.code} mono tags={s.builtin && <Tag>{t("common.builtIn")}</Tag>} /> },
          { title: t("paramMap.inheritsFrom"), width: 140, render: (_, s) => (s.base ? (styles.find((x) => x.code === s.base)?.name ?? s.base) : "—") },
          { title: t("common.description"), minWidth: 200, render: (_, s) => s.description || "—" },
          { title: t("paramMap.updatedOn"), width: 120, render: (_, s) => (s.updated_at ? day(s.updated_at) : "—") },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, s) => (
              <RowActions
                items={[
                  { key: "edit", label: can.write ? t("common.edit") : t("common.view"), primary: true, onClick: () => setEditing({ style: s }) },
                  !s.builtin && { key: "remove", label: t("common.delete"), danger: true, disabled: !can.owner, hint: can.ownerHint, onClick: () => remove(s) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && q.data && <MapForm catalog={q.data} style={editing.style} onClose={() => setEditing(null)} />}
    </Drawer>
  );
}

interface FormValues {
  code: string;
  name: string;
  description?: string;
  base?: string | null;
  templates: string;
}

const EXAMPLE = `{
  "openai": {
    "thinking": {
      "adaptive": {"enable_thinking": true},
      "off": {"enable_thinking": false}
    }
  }
}`;

function parseTemplates(text: string): ParamStyle["templates"] | null {
  if (!text.trim()) return {};
  try {
    return JSON.parse(text) as ParamStyle["templates"];
  } catch {
    return null;
  }
}

function MapForm({ catalog, style: s, onClose }: { catalog: ParamCatalog; style?: ParamStyle; onClose: () => void }) {
  const can = useCan();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<FormValues>();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const baseCode = Form.useWatch("base", form);
  const base = catalog.styles.find((x) => x.code === baseCode);

  async function submit(v: FormValues) {
    setBusy(true);
    setError(null);
    const body = { name: v.name.trim(), description: v.description ?? "", base: v.base || null, templates: parseTemplates(v.templates) ?? {} };
    try {
      if (s) await gateway.put(`/param-styles/${s.code}`, body);
      else await gateway.post("/param-styles", { ...body, code: v.code.trim() });
      await qc.invalidateQueries({ queryKey: CATALOG });
      message.success(t("paramMap.saved"));
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={s ? t("paramMap.edit") : t("paramMap.new")}
      width={720}
      busy={busy}
      disabled={!can.write}
      hint={can.writeHint}
      onClose={onClose}
      onSubmit={() => form.submit()}
    >
      <ErrorBox error={error} />
      <Form<FormValues>
        form={form}
        layout="vertical"
        disabled={!can.write}
        onFinish={(v) => void submit(v)}
        initialValues={{
          code: s?.code,
          name: s?.name,
          description: s?.description,
          base: s ? s.base : "standard",
          templates: s ? JSON.stringify(s.templates, null, 2) : EXAMPLE,
        }}
      >
        <div className="ops-cols-2">
          <Form.Item name="name" label={t("common.name")} rules={[{ required: true, whitespace: true, message: t("common.enterName") }]}>
            <Input maxLength={100} placeholder={t("paramMap.nameExample")} />
          </Form.Item>
          <Form.Item
            name="code"
            label={t("paramMap.code")}
            tooltip={t("common.cantChangeLater")}
            rules={[{ required: !s, pattern: /^[a-z][a-z0-9_-]{0,63}$/, message: t("paramMap.codeRule") }]}
          >
            <Input disabled={!can.write || !!s} className="ops-mono" placeholder={t("paramMap.codeExample")} />
          </Form.Item>
        </div>
        <Form.Item name="base" label={t("paramMap.inheritsFrom")} tooltip={t("paramMap.inheritHint")}>
          <Select allowClear placeholder={t("paramMap.noInherit")} options={catalog.styles.filter((x) => x.code !== s?.code).map((x) => ({ value: x.code, label: x.name }))} />
        </Form.Item>
        <Form.Item name="description" label={t("common.description")}>
          <Input maxLength={2000} />
        </Form.Item>
        <Form.Item
          name="templates"
          label={t("paramMap.rules")}
          tooltip={t("paramMap.rulesHint", { any: '"*"', slot: '"{value}"' })}
          rules={[{ validator: async (_, v: string) => (parseTemplates(v ?? "") ? undefined : Promise.reject(new Error(t("paramMap.badJson")))) }]}
        >
          <Input.TextArea rows={14} className="ops-mono" spellCheck={false} />
        </Form.Item>
      </Form>
      <Collapse
        ghost
        items={[
          {
            key: "generic",
            label: t("paramMap.commonParams"),
            children: (
              <DataTable
                inset
                rowKey="key"
                dataSource={catalog.generic}
                pagination={LOCAL_PAGING}
                columns={[
                  { title: t("common.parameter"), minWidth: 180, render: (_, g) => <NameCell name={g.label} sub={g.key} mono /> },
                  { title: t("common.description"), minWidth: 220, dataIndex: "description" },
                  { title: t("paramMap.values"), width: 180, render: (_, g) => (g.placeholder_only ? t("paramMap.placeholderOnly", { key: g.key }) : g.choices?.length ? g.choices.join(t("common.listSeparator")) : t("paramMap.number")) },
                ]}
              />
            ),
          },
          ...(base
            ? [{ key: "base", label: t("paramMap.rulesOf", { name: base.name }), children: <pre className="ops-code">{JSON.stringify(base.templates, null, 2)}</pre> }]
            : []),
        ]}
      />
    </FormDrawer>
  );
}

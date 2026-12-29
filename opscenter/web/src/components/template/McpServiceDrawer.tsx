"use client";

import { DataTable, FormDrawer, RowActions } from "@atlas/ui";
import {
  type Connection,
  ConnectionFields,
  CredentialFields,
  EffectTag,
  FormField,
  GW_EFFECT,
  GW_KIND,
  type GwCredential,
  type GwCredentialIn,
  type GwEffect,
  type GwKind,
  type GwRestMapping,
  type GwVisibility,
  IdentityCheckbox,
  MONO,
  Muted,
  RestMappingFields,
  SectionTitle,
  connectionBody,
  connectionOf,
  credentialBody,
  credentialOf,
  emptyConnection,
  restMappingOf,
} from "@atlas/mcp-forms-ui";
import { App, Button, Input, Radio, Segmented, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import type { McpService, McpServiceDraft, McpTool } from "./api";

const NAME = /^[a-z][a-z0-9-]{1,23}$/;
const MODEL_TOOL_NAME = /^[A-Za-z0-9_-]{1,64}$/;
const SELECTED_PLACEHOLDER: Record<GwKind, string> = {
  mcp: "",
  rest: t("mcp.restExample"),
  grpc: t("mcp.grpcExample"),
};

export function McpServiceDrawer({
  initial,
  taken,
  busy,
  onCancel,
  onSave,
}: {
  initial: McpService | null;
  taken: string[];
  busy: boolean;
  onCancel: () => void;
  onSave: (svc: McpServiceDraft) => void;
}) {
  const { message } = App.useApp();
  const [kind, setKindRaw] = useState<GwKind>(initial?.kind ?? "rest");
  const [name, setName] = useState(initial?.name ?? "");
  const [displayName, setDisplayName] = useState(initial?.display_name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [visibility, setVisibility] = useState<GwVisibility>(initial?.visibility ?? "public");
  const [passIdentity, setPassIdentity] = useState(initial?.pass_identity ?? false);
  const [connection, setConnection] = useState<Connection>(
    initial ? connectionOf(initial.kind, initial.connection) : emptyConnection("rest"),
  );
  const saved: GwCredential | undefined = initial
    ? { ...initial.credential, hint: initial.secret_tail || null }
    : undefined;
  const [credential, setCredential] = useState<GwCredentialIn>(initial ? credentialOf(saved) : { type: "none" });
  const [selected, setSelected] = useState<string[]>(initial?.selected ?? []);
  const [tools, setTools] = useState<McpTool[]>(initial?.tools ?? []);
  const [tool, setTool] = useState<{ index: number; value: McpTool } | null>(null);
  const manual = kind === "rest" && connection.source === "manual";

  const setKind = (k: GwKind) => {
    setKindRaw(k);
    setConnection(emptyConnection(k));
    setCredential({ type: "none" });
    setSelected([]);
    setTools([]);
  };

  function submit() {
    const problem = (() => {
      if (!NAME.test(name)) return t("mcp.badSlug");
      if (taken.includes(name)) return t("mcp.slugExists", { name });
      if (!displayName.trim()) return t("mcp.enterName");
      if (!manual && kind !== "mcp" && selected.length === 0) return t("mcp.fillOne", { what: kind === "rest" ? t("mcp.endpoint") : t("mcp.method") });
      if (manual && tools.length === 0) return t("mcp.addOne");
      const renamed = initial && initial.name !== name;
      if (renamed && credential.type !== "none" && !credential.secret) return t("mcp.slugChanged");
      return null;
    })();
    if (problem) {
      message.error(problem);
      return;
    }
    onSave({
      kind,
      name,
      display_name: displayName.trim(),
      description: description.trim(),
      visibility,
      pass_identity: passIdentity,
      connection: connectionBody(kind, connection),
      credential: credentialBody(credential),
      selected: kind === "mcp" || manual ? [] : selected,
      tools: manual ? tools : [],
    });
  }

  return (
    <FormDrawer width={860} title={initial ? t("mcp.edit") : t("mcp.add")} busy={busy} onClose={onCancel} onSubmit={submit}>
      <SectionTitle>{t("mcp.kind")}</SectionTitle>
      <Segmented
        value={kind}
        onChange={(v) => setKind(v as GwKind)}
        options={Object.entries(GW_KIND).map(([value, k]) => ({ value, label: k.label }))}
      />

      <SectionTitle>{t("common.basicInfo")}</SectionTitle>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label={t("mcp.slug")}>
          <Input value={name} onChange={(e) => setName(e.target.value.trim().toLowerCase())} placeholder={t("mcp.slugHint")} />
        </FormField>
        <FormField label={t("common.name")}>
          <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={100} />
        </FormField>
      </div>
      <FormField label={t("common.description")}>
        <Input value={description} onChange={(e) => setDescription(e.target.value)} />
      </FormField>
      <FormField label={t("common.visibility")}>
        <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value)}>
          <Radio value="public">{t("mcp.public")}</Radio>
          <Radio value="private">{t("mcp.private")}</Radio>
        </Radio.Group>
      </FormField>

      <SectionTitle>{t("mcp.connection")}</SectionTitle>
      <ConnectionFields kind={kind} value={connection} onChange={setConnection} manualHint={t("mcp.addInTools")} allowDescriptor={false} />

      <SectionTitle>{t("mcp.auth")}</SectionTitle>
      <CredentialFields kind={kind} value={credential} onChange={setCredential} saved={saved} />
      <IdentityCheckbox kind={kind} value={passIdentity} onChange={setPassIdentity} />

      <SectionTitle>{t("agent.tools")}</SectionTitle>
      {kind === "mcp" ? (
        <Muted>{t("mcp.readOnOpen")}</Muted>
      ) : manual ? (
        <>
          <DataTable<McpTool & { i: number }>
            inset
            rowKey="i"
            dataSource={tools.map((t, i) => ({ ...t, i }))}
            empty={t("mcp.noEndpoints")}
            columns={[
              { title: t("mcp.toolName"), width: 160, render: (_, t) => <code>{t.name}</code> },
              { title: t("mcp.effect"), width: 100, render: (_, t) => <EffectTag effect={t.effect} /> },
              {
                title: t("mcp.request"),
                width: 220,
                render: (_, t) => <span style={{ fontFamily: MONO }}>{`${String(t.mapping.method ?? "")} ${String(t.mapping.path ?? "")}`}</span>,
              },
              { title: t("common.description"), render: (_, t) => <Muted>{t.description}</Muted> },
              {
                title: t("common.actions"),
                width: 100,
                render: (_, row) => (
                  <RowActions
                    items={[
                      { key: "edit", label: t("common.edit"), primary: true, onClick: () => setTool({ index: row.i, value: tools[row.i]! }) },
                      { key: "remove", label: t("common.delete"), danger: true, onClick: () => setTools(tools.filter((_x, j) => j !== row.i)) },
                    ]}
                  />
                ),
              },
            ]}
          />
          <Button
            size="small"
            style={{ marginTop: 8 }}
            onClick={() => setTool({ index: -1, value: { name: "", description: "", effect: "read", mapping: {} } })}
          >
            {t("mcp.addEndpoint")}
          </Button>
        </>
      ) : (
        <FormField
          label={kind === "rest" ? t("mcp.endpoint") : t("mcp.method")}
        >
          <Select mode="tags" value={selected} onChange={setSelected} placeholder={SELECTED_PLACEHOLDER[kind]} tokenSeparators={[","]} open={false} />
        </FormField>
      )}

      {tool && (
        <ToolDrawer
          value={tool.value}
          isNew={tool.index < 0}
          baseUrl={String(connection.base_url ?? "")}
          service={name}
          taken={tools.filter((_t, i) => i !== tool.index).map((t) => t.name)}
          onCancel={() => setTool(null)}
          onSave={(t) => {
            setTools(tool.index < 0 ? [...tools, t] : tools.map((x, i) => (i === tool.index ? t : x)));
            setTool(null);
          }}
        />
      )}
    </FormDrawer>
  );
}

function ToolDrawer({
  value,
  isNew,
  baseUrl,
  service,
  taken,
  onCancel,
  onSave,
}: {
  value: McpTool;
  isNew: boolean;
  baseUrl: string;
  service: string;
  taken: string[];
  onCancel: () => void;
  onSave: (t: McpTool) => void;
}) {
  const { message } = App.useApp();
  const [name, setName] = useState(value.name);
  const [description, setDescription] = useState(value.description);
  const [effect, setEffect] = useState<GwEffect>(value.effect);
  const [mapping, setMapping] = useState<GwRestMapping>(restMappingOf(value.mapping));

  function submit() {
    if (!name || !MODEL_TOOL_NAME.test(`${service || "x"}__${name}`)) {
      message.error(t("mcp.badToolName"));
      return;
    }
    if (taken.includes(name)) {
      message.error(t("mcp.toolExists", { name }));
      return;
    }
    if (!description.trim()) {
      message.error(t("mcp.enterDescription"));
      return;
    }
    onSave({ name, description: description.trim(), effect, mapping: { ...mapping } });
  }

  return (
    <FormDrawer width={820} title={isNew ? t("mcp.addEndpoint") : t("mcp.editEndpoint")} okText={t("common.ok")} onClose={onCancel} onSubmit={submit}>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label={t("mcp.toolName")}>
          <Input value={name} onChange={(e) => setName(e.target.value.trim())} placeholder={t("mcp.toolNameHint")} />
        </FormField>
        <FormField label={t("mcp.effect")}>
          <Select value={effect} onChange={setEffect} options={Object.entries(GW_EFFECT).map(([v, e]) => ({ value: v, label: e.label }))} />
        </FormField>
      </div>
      <FormField label={t("common.description")}>
        <Input.TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder={t("mcp.toolDescription")} />
      </FormField>
      <RestMappingFields value={mapping} onChange={setMapping} baseUrl={baseUrl} />
    </FormDrawer>
  );
}

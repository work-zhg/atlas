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

import type { McpService, McpServiceDraft, McpTool } from "./api";

const NAME = /^[a-z][a-z0-9-]{1,23}$/;
const MODEL_TOOL_NAME = /^[A-Za-z0-9_-]{1,64}$/;
const SELECTED_PLACEHOLDER: Record<GwKind, string> = {
  mcp: "",
  rest: "例如：GET /search.json",
  grpc: "例如：shop.v1.OrderService/GetOrder",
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
      if (!NAME.test(name)) return "服务标识应为 2–24 位小写字母、数字或 -，以字母开头";
      if (taken.includes(name)) return `服务标识 ${name} 已存在`;
      if (!displayName.trim()) return "请填写名称";
      if (!manual && kind !== "mcp" && selected.length === 0) return `请至少填写一个${kind === "rest" ? "接口" : "方法"}`;
      if (manual && tools.length === 0) return "请至少添加一个接口";
      const renamed = initial && initial.name !== name;
      if (renamed && credential.type !== "none" && !credential.secret) return "修改服务标识后，请重新填写密钥";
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
    <FormDrawer width={860} title={initial ? "编辑 MCP 服务" : "添加 MCP 服务"} busy={busy} onClose={onCancel} onSubmit={submit}>
      <SectionTitle>接入方式</SectionTitle>
      <Segmented
        value={kind}
        onChange={(v) => setKind(v as GwKind)}
        options={Object.entries(GW_KIND).map(([value, k]) => ({ value, label: k.label }))}
      />

      <SectionTitle>基本信息</SectionTitle>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label="服务标识">
          <Input value={name} onChange={(e) => setName(e.target.value.trim().toLowerCase())} placeholder="小写字母、数字或 -，例如：serpapi" />
        </FormField>
        <FormField label="名称">
          <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={100} />
        </FormField>
      </div>
      <FormField label="描述">
        <Input value={description} onChange={(e) => setDescription(e.target.value)} />
      </FormField>
      <FormField label="可见范围">
        <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value)}>
          <Radio value="public">公开</Radio>
          <Radio value="private">私有</Radio>
        </Radio.Group>
      </FormField>

      <SectionTitle>连接</SectionTitle>
      <ConnectionFields kind={kind} value={connection} onChange={setConnection} manualHint="在「工具」中添加接口" allowDescriptor={false} />

      <SectionTitle>认证</SectionTitle>
      <CredentialFields kind={kind} value={credential} onChange={setCredential} saved={saved} />
      <IdentityCheckbox kind={kind} value={passIdentity} onChange={setPassIdentity} />

      <SectionTitle>工具</SectionTitle>
      {kind === "mcp" ? (
        <Muted>开通时自动读取全部工具</Muted>
      ) : manual ? (
        <>
          <DataTable<McpTool & { i: number }>
            inset
            rowKey="i"
            dataSource={tools.map((t, i) => ({ ...t, i }))}
            empty="暂无接口"
            columns={[
              { title: "工具名", width: 160, render: (_, t) => <code>{t.name}</code> },
              { title: "副作用", width: 100, render: (_, t) => <EffectTag effect={t.effect} /> },
              {
                title: "请求",
                width: 220,
                render: (_, t) => <span style={{ fontFamily: MONO }}>{`${String(t.mapping.method ?? "")} ${String(t.mapping.path ?? "")}`}</span>,
              },
              { title: "描述", render: (_, t) => <Muted>{t.description}</Muted> },
              {
                title: "操作",
                width: 100,
                render: (_, t) => (
                  <RowActions
                    items={[
                      { key: "edit", label: "编辑", primary: true, onClick: () => setTool({ index: t.i, value: tools[t.i]! }) },
                      { key: "remove", label: "删除", danger: true, onClick: () => setTools(tools.filter((_x, j) => j !== t.i)) },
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
            添加接口
          </Button>
        </>
      ) : (
        <FormField
          label={kind === "rest" ? "接口" : "方法"}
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
      message.error("工具名应为字母、数字、_ 或 -，与服务标识合计不超过 64 个字符");
      return;
    }
    if (taken.includes(name)) {
      message.error(`工具名 ${name} 已存在`);
      return;
    }
    if (!description.trim()) {
      message.error("请填写描述");
      return;
    }
    onSave({ name, description: description.trim(), effect, mapping: { ...mapping } });
  }

  return (
    <FormDrawer width={820} title={isNew ? "添加接口" : "编辑接口"} okText="确定" onClose={onCancel} onSubmit={submit}>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label="工具名">
          <Input value={name} onChange={(e) => setName(e.target.value.trim())} placeholder="小写字母、数字、下划线" />
        </FormField>
        <FormField label="副作用">
          <Select value={effect} onChange={setEffect} options={Object.entries(GW_EFFECT).map(([v, e]) => ({ value: v, label: e.label }))} />
        </FormField>
      </div>
      <FormField label="描述">
        <Input.TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="工具的用途和适用场景" />
      </FormField>
      <RestMappingFields value={mapping} onChange={setMapping} baseUrl={baseUrl} />
    </FormDrawer>
  );
}

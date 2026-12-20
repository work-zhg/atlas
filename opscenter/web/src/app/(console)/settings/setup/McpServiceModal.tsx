"use client";

/**
 * 新企业要登记的一个 MCP 服务：和 Atlas「接入服务」同一套表单零件（@atlas/mcp-forms-ui），
 * 原来是手写 MCP 网关登记文件的 JSON（Demo 式代码排查 2026-12-17 #15）。
 *
 * ★ 这里不能「发现」工具：发现要替企业连上游，运营中心没有这条路。MCP 服务开通时读全部工具；
 *   导入 OpenAPI、gRPC 照服务的接口文档填要用的接口；手工接口逐个定义。
 * ★ 密钥读出来只有末 4 位：类型没变、没填 = 沿用原来的（按服务标识对，所以改了标识要重填）。
 */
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
import { App, Button, Input, Modal, Radio, Segmented, Select, Space, Table } from "antd";
import { useState } from "react";

export interface McpTool {
  name: string;
  description: string;
  effect: GwEffect;
  mapping: Record<string, unknown>;
}

/** MCP 网关登记文件的格式（Atlas ops/setup.py 的 McpServiceSpec） */
export interface McpService {
  kind: GwKind;
  name: string;
  display_name: string;
  description: string;
  visibility: GwVisibility;
  pass_identity: boolean;
  connection: Record<string, unknown>;
  credential: GwCredentialIn;
  selected: string[];
  tools: McpTool[];
  /** 读出来时只给密钥末 4 位 */
  secret_tail?: string;
}

const NAME = /^[a-z][a-z0-9-]{1,23}$/;
/** 模型看到的是「服务标识__工具名」：各家模型工具名规则的共同子集（MCP 网关 catalog/definitions.py） */
const MODEL_TOOL_NAME = /^[A-Za-z0-9_-]{1,64}$/;
const SELECTED_PLACEHOLDER: Record<GwKind, string> = {
  mcp: "",
  rest: "如 GET /search.json（Method + 空格 + 路径，和接口文档里一样）",
  grpc: "如 shop.v1.OrderService/GetOrder（包.服务/方法）",
};

export function McpServiceModal({
  initial,
  taken,
  busy,
  onCancel,
  onSave,
}: {
  /** null = 新加 */
  initial: McpService | null;
  /** 别的服务已经用了的标识 */
  taken: string[];
  busy: boolean;
  onCancel: () => void;
  onSave: (svc: McpService) => void;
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
  // 原来的凭据：末 4 位当提示（类型没变、留空 = 沿用）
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
      if (!NAME.test(name)) return "服务标识：小写字母开头，2–24 位小写字母、数字、连字符";
      if (taken.includes(name)) return `已经有服务叫 ${name}`;
      if (!displayName.trim()) return "请填写名称";
      if (!manual && kind !== "mcp" && selected.length === 0) return `请至少填一个要用的${kind === "rest" ? "接口" : "方法"}`;
      if (manual && tools.length === 0) return "请至少添加一个接口";
      const renamed = initial && initial.name !== name;
      if (renamed && credential.type !== "none" && !credential.secret) return "改了服务标识，密钥要重新填";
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
    <Modal
      open
      width={860}
      title={initial ? `编辑 MCP 服务 · ${initial.display_name || initial.name}` : "添加 MCP 服务"}
      okText="保存"
      confirmLoading={busy}
      onCancel={onCancel}
      onOk={submit}
    >
      <SectionTitle>接入方式</SectionTitle>
      <Segmented
        value={kind}
        onChange={(v) => setKind(v as GwKind)}
        options={Object.entries(GW_KIND).map(([value, k]) => ({ value, label: k.label }))}
      />

      <SectionTitle>基本信息</SectionTitle>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label="服务标识" hint="企业的 MCP 网关里就叫这个，工具写成 mcp:标识:工具名">
          <Input value={name} onChange={(e) => setName(e.target.value.trim().toLowerCase())} placeholder="小写字母、数字、连字符，如 serpapi" />
        </FormField>
        <FormField label="名称">
          <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={100} />
        </FormField>
      </div>
      <FormField label="描述">
        <Input value={description} onChange={(e) => setDescription(e.target.value)} />
      </FormField>
      <FormField label="谁能用" hint="公开的，新企业的通用助手才带得上">
        <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value)}>
          <Radio value="public">所有人</Radio>
          <Radio value="private">企业里授权的人和智能体</Radio>
        </Radio.Group>
      </FormField>

      <SectionTitle>连接</SectionTitle>
      <ConnectionFields kind={kind} value={connection} onChange={setConnection} manualHint="在下面「工具」里逐个定义接口" allowDescriptor={false} />

      <SectionTitle>认证</SectionTitle>
      <CredentialFields kind={kind} value={credential} onChange={setCredential} saved={saved} />
      <IdentityCheckbox kind={kind} value={passIdentity} onChange={setPassIdentity} />

      <SectionTitle>工具</SectionTitle>
      {kind === "mcp" ? (
        <Muted>开通时从服务读取全部工具；企业之后可以自己停用不要的</Muted>
      ) : manual ? (
        <>
          <Table<McpTool & { i: number }>
            size="small"
            rowKey="i"
            pagination={false}
            dataSource={tools.map((t, i) => ({ ...t, i }))}
            locale={{ emptyText: "还没有接口" }}
            columns={[
              { title: "工具名", width: 160, render: (_, t) => <code>{t.name}</code> },
              { title: "副作用", width: 100, render: (_, t) => <EffectTag effect={t.effect} /> },
              {
                title: "映射到",
                width: 220,
                render: (_, t) => <span style={{ fontFamily: MONO }}>{`${String(t.mapping.method ?? "")} ${String(t.mapping.path ?? "")}`}</span>,
              },
              { title: "描述", render: (_, t) => <Muted>{t.description}</Muted> },
              {
                title: "",
                width: 110,
                render: (_, t) => (
                  <Space size={0}>
                    <Button type="link" size="small" onClick={() => setTool({ index: t.i, value: tools[t.i]! })}>
                      编辑
                    </Button>
                    <Button type="link" size="small" danger onClick={() => setTools(tools.filter((_x, j) => j !== t.i))}>
                      删除
                    </Button>
                  </Space>
                ),
              },
            ]}
          />
          <Button
            size="small"
            style={{ marginTop: 8 }}
            onClick={() => setTool({ index: -1, value: { name: "", description: "", effect: "read", mapping: {} } })}
          >
            ＋ 添加接口
          </Button>
        </>
      ) : (
        <FormField
          label={kind === "rest" ? "要用的接口" : "要用的方法"}
          hint="这里不能自动发现，照服务的接口文档填；开通时按这些登记，每个变成一个工具"
        >
          <Select mode="tags" value={selected} onChange={setSelected} placeholder={SELECTED_PLACEHOLDER[kind]} tokenSeparators={[","]} open={false} />
        </FormField>
      )}

      {tool && (
        <ToolModal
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
    </Modal>
  );
}

function ToolModal({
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
  /** 服务标识：工具名连上它不能超长 */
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
      message.error("工具名：字母、数字、下划线、连字符，连上服务标识不超过 64 个字符");
      return;
    }
    if (taken.includes(name)) {
      message.error(`已经有工具叫 ${name}`);
      return;
    }
    if (!description.trim()) {
      message.error("请填写描述：模型靠它判断什么时候用");
      return;
    }
    onSave({ name, description: description.trim(), effect, mapping: { ...mapping } });
  }

  return (
    <Modal open width={980} title={isNew ? "添加接口" : `编辑接口 ${value.name}`} okText="确定" onCancel={onCancel} onOk={submit}>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label="工具名">
          <Input value={name} onChange={(e) => setName(e.target.value.trim())} placeholder="小写字母、数字、下划线" />
        </FormField>
        <FormField label="副作用" hint="会修改数据的工具，执行前可以要求确认">
          <Select value={effect} onChange={setEffect} options={Object.entries(GW_EFFECT).map(([v, e]) => ({ value: v, label: e.label }))} />
        </FormField>
      </div>
      <FormField label="描述">
        <Input.TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="告诉模型这个工具做什么、什么时候用" />
      </FormField>
      <RestMappingFields value={mapping} onChange={setMapping} baseUrl={baseUrl} />
    </Modal>
  );
}

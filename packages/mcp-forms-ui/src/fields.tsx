"use client";

import { Checkbox, Input, Radio, Select, Tag, Typography, Upload } from "antd";
import type { CSSProperties, ReactNode } from "react";

import {
  GW_CREDENTIAL_LABEL,
  GW_CREDENTIAL_TYPES,
  GW_EFFECT,
  GW_KIND,
  type GwCredential,
  type GwCredentialIn,
  type GwEffect,
  type GwKind,
  type GwVisibility,
  TLS_LABEL,
} from "./types";

export function Muted({ children, style }: { children: ReactNode; style?: CSSProperties }) {
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12, ...style }}>
      {children}
    </Typography.Text>
  );
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return (
    <Typography.Text type="secondary" style={{ display: "block", fontSize: 12, margin: "20px 0 10px" }}>
      {children}
    </Typography.Text>
  );
}

export const MONO = "var(--mono, ui-monospace, SFMono-Regular, Menlo, monospace)";

export function KindTag({ kind }: { kind: GwKind }) {
  return <Tag color={kind === "mcp" ? "purple" : kind === "rest" ? "geekblue" : "cyan"}>{GW_KIND[kind].label}</Tag>;
}

export function VisibilityTag({ visibility }: { visibility: GwVisibility }) {
  return visibility === "public" ? <Tag color="blue">公开</Tag> : <Tag>私有</Tag>;
}

export function EffectTag({ effect }: { effect: GwEffect }) {
  const e = GW_EFFECT[effect];
  return <Tag color={e.color}>{e.label}</Tag>;
}

export function FormField({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ fontSize: 13, marginBottom: 4 }}>{label}</div>
      {children}
      {hint && <Muted style={{ display: "block", marginTop: 4 }}>{hint}</Muted>}
    </div>
  );
}

export type Connection = Record<string, unknown> & { source?: "openapi" | "manual" };

export function emptyConnection(kind: GwKind): Connection {
  if (kind === "mcp") return { url: "", transport: "streamable" };
  if (kind === "rest") return { base_url: "", spec_url: "", source: "openapi" };
  return { address: "", tls: "plaintext", discovery: "reflection" };
}

export function connectionOf(kind: GwKind, saved: Record<string, unknown>): Connection {
  if (kind === "rest") return { ...saved, source: saved.spec_url ? "openapi" : "manual" };
  return { ...saved };
}

export function connectionBody(kind: GwKind, c: Connection): Record<string, unknown> {
  const { source, ...rest } = c;
  if (kind === "rest" && source === "manual") return { ...rest, spec_url: "" };
  return rest;
}

export const str = (v: unknown) => (typeof v === "string" ? v : "");

export function ConnectionFields({
  kind,
  value,
  onChange,
  descriptor,
  manualHint = "登记后在「工具」里逐个添加接口",
  allowDescriptor = true,
}: {
  kind: GwKind;
  value: Connection;
  onChange: (next: Connection) => void;
  descriptor?: { value: string | null; onChange: (b64: string | null) => void };
  manualHint?: string;
  allowDescriptor?: boolean;
}) {
  const set = (patch: Connection) => onChange({ ...value, ...patch });
  if (kind === "mcp") {
    return (
      <FormField label="地址" hint="只接远程 MCP Server；stdio 的 MCP Server 先单独部署成 HTTP 服务（放在 K8s Pod 里）再登记">
        <div style={{ display: "flex", gap: 8 }}>
          <Input value={str(value.url)} onChange={(e) => set({ url: e.target.value.trim() })} placeholder="http://xxx-mcp.ns:8000/mcp" />
          <Select
            style={{ width: 200 }}
            value={str(value.transport) || "streamable"}
            onChange={(v) => set({ transport: v })}
            options={[
              { value: "streamable", label: "Streamable HTTP" },
              { value: "sse", label: "SSE（旧版协议）" },
            ]}
          />
        </div>
      </FormField>
    );
  }
  if (kind === "rest") {
    const source = value.source ?? "openapi";
    return (
      <>
        <FormField label="Base URL">
          <Input value={str(value.base_url)} onChange={(e) => set({ base_url: e.target.value.trim() })} placeholder="http://xxx-api.ns:8080/api" />
        </FormField>
        <FormField
          label="接口定义"
          hint={source === "openapi" ? "支持 OpenAPI 3.x、Swagger 2.0（JSON 或 YAML）；一个操作转成一个工具" : manualHint}
        >
          <Radio.Group value={source} onChange={(e) => set({ source: e.target.value })}>
            <Radio value="openapi">导入 OpenAPI</Radio>
            <Radio value="manual">手工添加</Radio>
          </Radio.Group>
          {source === "openapi" && (
            <Input
              style={{ marginTop: 6 }}
              value={str(value.spec_url)}
              onChange={(e) => set({ spec_url: e.target.value.trim() })}
              placeholder="http://xxx-api.ns:8080/openapi.json"
            />
          )}
        </FormField>
      </>
    );
  }
  const discovery = allowDescriptor ? str(value.discovery) || "reflection" : "reflection";
  return (
    <>
      <FormField label="地址">
        <div style={{ display: "flex", gap: 8 }}>
          <Input value={str(value.address)} onChange={(e) => set({ address: e.target.value.trim() })} placeholder="xxx-svc.ns:9090" />
          <Select
            style={{ width: 200 }}
            value={str(value.tls) || "plaintext"}
            onChange={(v) => set({ tls: v })}
            options={Object.entries(TLS_LABEL).map(([v, label]) => ({ value: v, label }))}
          />
        </div>
      </FormField>
      <FormField label="方法发现" hint={allowDescriptor ? undefined : "按服务端反射发现方法"}>
        {allowDescriptor && (
          <Radio.Group value={discovery} onChange={(e) => set({ discovery: e.target.value })}>
            <Radio value="reflection">服务端反射</Radio>
            <Radio value="descriptor">上传描述文件</Radio>
          </Radio.Group>
        )}
      </FormField>
      {discovery === "descriptor" && descriptor && <DescriptorUpload {...descriptor} />}
    </>
  );
}

export function DescriptorUpload({ value, onChange }: { value: string | null; onChange: (b64: string | null) => void }) {
  return (
    <FormField
      label="描述文件"
      hint={
        <>
          只接受 FileDescriptorSet：<code>protoc --include_imports --descriptor_set_out=api.pb *.proto</code>
          （不支持直接上传 .proto 文本）
        </>
      }
    >
      <Upload
        accept=".pb,.desc,.protoset,.bin"
        maxCount={1}
        beforeUpload={(file) => {
          void file.arrayBuffer().then((buf) => {
            let bin = "";
            for (const b of new Uint8Array(buf)) bin += String.fromCharCode(b);
            onChange(btoa(bin));
          });
          return false;
        }}
        onRemove={() => onChange(null)}
      >
        <a>{value ? "换一个文件" : "选择文件"}</a>
      </Upload>
    </FormField>
  );
}

export function credentialOf(saved: GwCredential | undefined): GwCredentialIn {
  if (!saved) return { type: "none", secret: "" };
  const { hint: _hint, ...rest } = saved;
  return { ...rest, secret: "" };
}

export function credentialLabel(c: GwCredential): string {
  const label = GW_CREDENTIAL_LABEL[c.type];
  if (c.type === "none") return label;
  const where = c.type === "apikey" ? `（${c.where === "query" ? "查询参数" : "请求头"} ${c.key ?? ""}）` : "";
  const named = c.type === "header" || c.type === "metadata" ? `（${c.key ?? ""}）` : "";
  return `${label}${where}${named}${c.hint ? ` · ${c.hint}` : ""}`;
}

export function CredentialFields({
  kind,
  value,
  onChange,
  saved,
}: {
  kind: GwKind;
  value: GwCredentialIn;
  onChange: (next: GwCredentialIn) => void;
  saved?: GwCredential;
}) {
  const set = (patch: Partial<GwCredentialIn>) => onChange({ ...value, ...patch });
  const keeps = saved && saved.type === value.type && saved.hint;
  const secretPh = keeps ? `已保存（${saved.hint}），留空不修改` : "";
  const text = (k: keyof GwCredentialIn, label: string, placeholder = "") => (
    <FormField label={label}>
      <Input value={value[k] ?? ""} onChange={(e) => set({ [k]: e.target.value })} placeholder={placeholder} />
    </FormField>
  );
  const secret = (label: string, multiline = false) => (
    <FormField label={label}>
      {multiline ? (
        <Input.TextArea rows={3} value={value.secret ?? ""} onChange={(e) => set({ secret: e.target.value })} placeholder={secretPh} />
      ) : (
        <Input.Password value={value.secret ?? ""} onChange={(e) => set({ secret: e.target.value })} placeholder={secretPh} autoComplete="new-password" />
      )}
    </FormField>
  );
  const grid = (children: ReactNode) => <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>{children}</div>;

  return (
    <>
      <FormField label="服务的认证信息" hint="保存后不再显示；调用的人和智能体拿不到它">
        <Select
          style={{ width: 280 }}
          value={value.type}
          onChange={(type) => onChange(saved && saved.type === type ? credentialOf(saved) : { type, secret: "" })}
          options={GW_CREDENTIAL_TYPES[kind].map((t) => ({ value: t, label: GW_CREDENTIAL_LABEL[t] }))}
        />
      </FormField>
      {value.type === "apikey" &&
        grid(
          <>
            <FormField label="位置">
              <Select
                value={value.where || "header"}
                onChange={(where) => set({ where })}
                options={[
                  { value: "header", label: "请求头" },
                  { value: "query", label: "查询参数" },
                ]}
              />
            </FormField>
            {text("key", "名称", "X-Api-Key")}
          </>,
        )}
      {value.type === "apikey" && secret("值")}
      {value.type === "bearer" && secret("Token")}
      {value.type === "header" && grid(<>{text("key", "请求头名称", "X-Token")}{secret("值")}</>)}
      {value.type === "basic" && grid(<>{text("user", "用户名")}{secret("密码")}</>)}
      {value.type === "oauth2" && (
        <>
          {text("token_url", "Token 地址", "https://idp.example.com/oauth2/token")}
          {grid(<>{text("user", "client_id")}{secret("client_secret")}</>)}
          {text("scope", "scope（可选）")}
          <Muted style={{ display: "block", marginTop: -6, marginBottom: 12 }}>自动换取 Token，过期前复用</Muted>
        </>
      )}
      {value.type === "metadata" && grid(<>{text("key", "键", "authorization")}{secret("值")}</>)}
      {value.type === "mtls" && (
        <>
          <FormField label="客户端证书（PEM）">
            <Input.TextArea rows={3} value={value.cert ?? ""} onChange={(e) => set({ cert: e.target.value })} />
          </FormField>
          {secret("私钥（PEM）", true)}
        </>
      )}
    </>
  );
}

export function credentialBody(c: GwCredentialIn): GwCredentialIn {
  return c.type === "apikey" && !c.where ? { ...c, where: "header" } : c;
}

export function IdentityCheckbox({ kind, value, onChange }: { kind: GwKind; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <Checkbox checked={value} onChange={(e) => onChange(e.target.checked)}>
      把调用者身份传给服务（{kind === "grpc" ? "metadata x-auth-uid、x-uid" : "请求头 X-Auth-Uid、X-Uid"} 等）
    </Checkbox>
  );
}

import type { CredentialIn, CredentialOut, CredentialType, Effect, GrpcStream, ServiceKind, Visibility } from "@atlas/api-types/mcpgateway";

export type GwKind = ServiceKind;
export type GwVisibility = Visibility;
export type GwEffect = Effect;

export const GW_KIND: Record<GwKind, { label: string; desc: string }> = {
  mcp: { label: "MCP 服务", desc: "填写服务地址，自动读取工具列表" },
  rest: { label: "接口文档导入", desc: "导入 OpenAPI 文档或手工填写，每个接口变成一个工具" },
  grpc: { label: "gRPC 导入", desc: "自动发现服务里的方法，每个方法变成一个工具" },
};

export const GW_EFFECT: Record<GwEffect, { label: string; color: string }> = {
  read: { label: "只读", color: "success" },
  write: { label: "有副作用", color: "warning" },
  destructive: { label: "破坏性", color: "error" },
};

export const GW_CREDENTIAL_TYPES: Record<GwKind, CredentialType[]> = {
  mcp: ["none", "bearer", "header", "oauth2"],
  rest: ["none", "apikey", "bearer", "basic", "oauth2"],
  grpc: ["none", "metadata", "mtls"],
};

export const GW_CREDENTIAL_LABEL: Record<CredentialType, string> = {
  none: "不需要",
  apikey: "API Key",
  bearer: "Bearer Token",
  header: "自定义请求头",
  basic: "Basic（用户名 + 密码）",
  oauth2: "OAuth2 client_credentials",
  metadata: "metadata 键值",
  mtls: "mTLS 客户端证书",
};

export type GwCredential = CredentialOut;

export type GwCredentialIn = CredentialIn & { type: CredentialType };

export interface GwRestParam {
  name: string;
  in: "path" | "query" | "header" | "body";
  type: string;
  required: boolean;
  fixed: string;
  description: string;
  field: string;
}

export interface GwGrpcMapping {
  method: string;
  stream: GrpcStream;
  request: string;
  response: string;
}

export type GwRestMapping = {
  method: string;
  path: string;
  params: GwRestParam[];
  pick: string;
  limit_kb: number;
};

export const STREAM_LABEL: Record<GrpcStream, string> = {
  unary: "一元",
  server: "服务端流",
  client: "客户端流",
  bidi: "双向流",
};

export const TLS_LABEL: Record<string, string> = { plaintext: "明文（集群内）", tls: "TLS", mtls: "mTLS" };

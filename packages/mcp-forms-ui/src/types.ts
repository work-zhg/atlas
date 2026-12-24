/**
 * MCP 网关登记一个服务用到的类型和取值：类型由网关的接口说明生成，校验以网关为准。
 */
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

/** 每种服务能用哪些上游凭据（网关 upstreams/credentials.py 的 BY_KIND） */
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

/** 存着的凭据。hint 是「••••末 4 位」，没有密钥为 null */
export type GwCredential = CredentialOut;

/** 要保存的凭据：secret 留空 = 沿用原来的（类型没变时） */
export type GwCredentialIn = CredentialIn & { type: CredentialType };

export interface GwRestParam {
  name: string;
  in: "path" | "query" | "header" | "body";
  type: string;
  required: boolean;
  /** 固定值：每次都按它发给上游，不出现在工具参数里 */
  fixed: string;
  description: string;
  /** 发给上游时用的名字（缺省同 name）；整个请求体是 $ */
  field: string;
}

// 工具的映射：网关按服务的种类存，接口说明里只说是个对象。MCP 服务的工具没有映射
// ★ REST 的用 type 不用 interface：要能直接当「对象」传给接口

/** gRPC：哪个方法；接入时由网关从服务定义里读出来，不在界面上改 */
export interface GwGrpcMapping {
  method: string;
  stream: GrpcStream;
  request: string;
  response: string;
}

/** REST：restMappingOf 补齐缺的 */
export type GwRestMapping = {
  method: string;
  path: string;
  params: GwRestParam[];
  /** JSONPath，只取响应里的这部分；空 = 整个响应体 */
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

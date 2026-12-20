/**
 * MCP 网关登记一个服务用到的类型和取值（网关 api/schemas.py、upstreams/credentials.py）。
 * 值的形状就是网关接口、登记文件（deploy/server/mcp-*.yaml）要的，校验以网关为准。
 */

export type GwKind = "mcp" | "rest" | "grpc";
export type GwVisibility = "public" | "private";
export type GwEffect = "read" | "write" | "destructive";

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
export const GW_CREDENTIAL_TYPES: Record<GwKind, string[]> = {
  mcp: ["none", "bearer", "header", "oauth2"],
  rest: ["none", "apikey", "bearer", "basic", "oauth2"],
  grpc: ["none", "metadata", "mtls"],
};

export const GW_CREDENTIAL_LABEL: Record<string, string> = {
  none: "不需要",
  apikey: "API Key",
  bearer: "Bearer Token",
  header: "自定义请求头",
  basic: "Basic（用户名 + 密码）",
  oauth2: "OAuth2 client_credentials",
  metadata: "metadata 键值",
  mtls: "mTLS 客户端证书",
};

export interface GwCredential {
  type: string;
  key?: string | null;
  where?: string | null;
  user?: string | null;
  token_url?: string | null;
  scope?: string | null;
  cert?: string | null;
  /** 「••••末 4 位」；没有为 null */
  hint?: string | null;
}

/** secret 留空 = 沿用原来的（类型没变时） */
export interface GwCredentialIn extends Omit<GwCredential, "hint"> {
  secret?: string | null;
}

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

export interface GwRestMapping {
  method: string;
  path: string;
  params: GwRestParam[];
  /** JSONPath，只取响应里的这部分；空 = 整个响应体 */
  pick: string;
  limit_kb: number;
}

export const STREAM_LABEL: Record<string, string> = {
  unary: "一元",
  server: "服务端流",
  client: "客户端流",
  bidi: "双向流",
};

export const TLS_LABEL: Record<string, string> = { plaintext: "明文（集群内）", tls: "TLS", mtls: "mTLS" };

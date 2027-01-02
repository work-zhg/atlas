import type { CredentialIn, CredentialOut, CredentialType, Effect, GrpcStream, ServiceKind, Visibility } from "@atlas/api-types/mcpgateway";

import { t } from "./i18n";

export type GwKind = ServiceKind;
export type GwVisibility = Visibility;
export type GwEffect = Effect;

export const GW_KIND: Record<GwKind, { label: string; desc: string }> = {
  mcp: { label: t("kind.mcp"), desc: t("kind.mcpHint") },
  rest: { label: t("kind.api"), desc: t("kind.apiHint") },
  grpc: { label: t("kind.grpc"), desc: t("kind.grpcHint") },
};

export const GW_EFFECT: Record<GwEffect, { label: string; color: string }> = {
  read: { label: t("common.readOnly"), color: "success" },
  write: { label: t("effect.write"), color: "warning" },
  destructive: { label: t("effect.destructive"), color: "error" },
};

export const GW_CREDENTIAL_TYPES: Record<GwKind, CredentialType[]> = {
  mcp: ["none", "bearer", "header", "basic", "oauth2"],
  rest: ["none", "apikey", "bearer", "basic", "oauth2"],
  grpc: ["none", "metadata", "mtls"],
};

export const GW_CREDENTIAL_LABEL: Record<CredentialType, string> = {
  none: t("auth.none"),
  apikey: "API Key",
  bearer: "Bearer Token",
  header: t("auth.custom"),
  basic: t("auth.basic"),
  oauth2: "OAuth2 client_credentials",
  metadata: t("auth.metadata"),
  mtls: t("auth.mtls"),
};

export type GwCredential = CredentialOut;

export type GwCredentialIn = CredentialIn & { type: CredentialType };

export interface GwParamShape {
  type?: string;
  description?: string;
  enum?: (string | number | boolean)[];
  required?: string[];
  items?: GwParamShape;
  properties?: Record<string, GwParamShape>;
}

export interface GwRestParam {
  name: string;
  in: "path" | "query" | "header" | "body";
  type: string;
  required: boolean;
  fixed: string;
  description: string;
  field: string;
  enum?: GwParamShape["enum"];
  items?: GwParamShape;
  properties?: GwParamShape["properties"];
  required_properties?: string[];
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
  unary: t("stream.unary"),
  server: t("stream.server"),
  client: t("stream.client"),
  bidi: t("stream.both"),
};

export const TLS_LABEL: Record<string, string> = { plaintext: t("grpc.plaintext"), tls: "TLS", mtls: "mTLS" };

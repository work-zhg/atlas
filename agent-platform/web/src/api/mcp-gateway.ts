"use client";

/**
 * MCP 网关（atlas-mcpgateway，原型 agent-platform/doc/prototype/mcp-gateway.html）的管理端接口。
 *
 *   服务       登记（MCP 代理 / REST 转换 / gRPC 转换）、改连接和凭据、停用；工具的增删改、停用、试调   MCP 管理员
 *   授权       给 API Key 授服务级或工具级权限；增删所有者                                      服务所有者、MCP 管理员
 *   API Key    用户 Key（本人申请）；智能体 Key（Atlas 建智能体时申请，管理员可补申请）            本人、MCP 管理员
 *
 * ★ 浏览器经网关同源调它（lib/http.ts 的 MCP_GATEWAY_API_BASE），身份由网关写入。
 * ★ 「被哪些智能体引用」只有 Atlas 知道：仍然走 Atlas 的 /v1/mcp/servers/{名字}（api/catalog.ts）。
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  ClientKeyIn,
  ConnectionIn,
  DiscoverIn,
  GrantIn,
  ImportIn,
  KeyGrantsIn,
  KeyOut,
  ServiceIn,
  ServicePatch,
  ToolIn,
  ToolPatch,
} from "@atlas/api-types/mcpgateway";
import type { GwCredentialIn, GwRestMapping } from "@atlas/mcp-forms-ui";

import { mcpGatewayHttp as gw } from "@/lib/http";

// ═══════════════════════════════════════════════ 类型（网关 api/schemas.py）

// 登记服务用的类型和取值在共享包里（运营中心「新企业的 MCP 服务」也用）
export {
  GW_CREDENTIAL_LABEL,
  GW_CREDENTIAL_TYPES,
  GW_EFFECT,
  GW_KIND,
  type GwCredential,
  type GwCredentialIn,
  type GwEffect,
  type GwKind,
  type GwRestMapping,
  type GwRestParam,
  type GwVisibility,
} from "@atlas/mcp-forms-ui";

export type {
  DiscoveredOut as GwDiscovered,
  DiscoveredToolOut as GwDiscoveredTool,
  KeyGrantOut as GwKeyGrant,
  KeyOut as GwKey,
  KeyRefOut as GwKeyRef,
  KeySecretOut as GwKeySecret,
  MeOut as GwMe,
  MyAccessOut as GwMyAccess,
  OwnerOut as GwOwner,
  RpcErrorOut as GwRpcError,
  ServerGrantsOut as GwServerGrants,
  ServiceDetailOut as GwServiceDetail,
  ServiceIn as GwServiceIn,
  ServiceOut as GwService,
  ServiceScopeOut as GwServiceScope,
  ToolBriefOut as GwToolBrief,
  ToolOut as GwTool,
  TryOut as GwTryOut,
} from "@atlas/api-types/mcpgateway";

/** 手工加的工具（只有 REST 有）：映射的形状由共享的表单定 */
export type GwToolIn = Omit<ToolIn, "mapping"> & { mapping: GwRestMapping };

export const GW_KEY_STATUS: Record<KeyOut["status"], { label: string; color: string }> = {
  active: { label: "正常", color: "success" },
  blocked: { label: "已停用", color: "default" },
};

export const GW_CLIENT_TYPE: Record<string, string> = { Agent: "智能体" };

// ═══════════════════════════════════════════════ 查询

export interface GwKeyQuery {
  key_type: KeyOut["key_type"];
  status?: KeyOut["status"];
  q?: string;
  limit: number;
  offset: number;
}

export interface GwKeyOptionQuery {
  key_type?: KeyOut["key_type"];
  status?: KeyOut["status"];
  q?: string;
  /** 只要这些客户端编码的：查谁已经有 Key 了 */
  client_code?: string[];
  limit?: number;
}

const ROOT = "mcpgw";
const k = {
  me: [ROOT, "me"] as const,
  services: [ROOT, "services"] as const,
  service: (name: string) => [ROOT, "service", name] as const,
  grants: (name: string) => [ROOT, "grants", name] as const,
  serviceTools: [ROOT, "service-tools"] as const,
  keyOptions: (query: GwKeyOptionQuery) => [ROOT, "key-options", query] as const,
  myKey: [ROOT, "keys", "me"] as const,
  keys: (query: GwKeyQuery) => [ROOT, "keys", "list", query] as const,
  keyGrants: (id: string) => [ROOT, "keys", "grants", id] as const,
  clientTypes: [ROOT, "client-types"] as const,
  users: (q: string) => [ROOT, "users", q] as const,
};

export function useGwMe() {
  return useQuery({
    queryKey: k.me,
    queryFn: () => gw.get("/api/v1/me"),
    staleTime: 60_000,
    // 网关没部署 / 连不上：导航里不显示 MCP，不反复重试
    retry: false,
  });
}

export function useGwServices() {
  return useQuery({
    queryKey: k.services,
    queryFn: () => gw.get("/api/v1/services"),
    staleTime: 15_000,
    retry: 1,
  });
}

export function useGwService(name: string | undefined) {
  return useQuery({
    queryKey: k.service(name ?? ""),
    queryFn: () => gw.get(`/api/v1/services/${name}`),
    enabled: !!name,
  });
}

export function useGwGrants(name: string, enabled: boolean) {
  return useQuery({
    queryKey: k.grants(name),
    queryFn: () => gw.get(`/api/v1/services/${name}/grants`),
    enabled,
  });
}

/** {私有服务: 工具}：给一把 Key 配多个服务时选工具用 */
export function useGwServiceTools() {
  return useQuery({
    queryKey: k.serviceTools,
    queryFn: () => gw.get("/api/v1/service-tools"),
  });
}

/** 下拉框里选 Key（所有者、管理员）：匹配的前 limit 把，更多的靠输入关键字缩小 */
export function useGwKeyOptions(query: GwKeyOptionQuery, enabled = true) {
  return useQuery({
    queryKey: k.keyOptions(query),
    queryFn: () => gw.get("/api/v1/key-options", { ...query }),
    enabled,
    placeholderData: (prev) => prev,
  });
}

export function useGwMyKey() {
  return useQuery({ queryKey: k.myKey, queryFn: () => gw.get("/api/v1/keys/me") });
}

/** 一页 Key（管理员）：新申请的在前，自己的用户 Key 排在最前 */
export function useGwKeys(query: GwKeyQuery, enabled: boolean) {
  return useQuery({
    queryKey: k.keys(query),
    queryFn: () => gw.get("/api/v1/keys", { ...query }),
    enabled,
    placeholderData: (prev) => prev,
  });
}

/** 这把 Key 在私有服务上的权限（现查用户中心，不走缓存） */
export function useGwKeyGrants(id: string | undefined) {
  return useQuery({
    queryKey: k.keyGrants(id ?? ""),
    queryFn: () => gw.get(`/api/v1/keys/${id}/grants`),
    enabled: !!id,
  });
}

export function useGwClientTypes(enabled: boolean) {
  return useQuery({
    queryKey: k.clientTypes,
    queryFn: () => gw.get("/api/v1/client-types"),
    enabled,
    staleTime: 300_000,
  });
}

export function useGwUsers(q: string) {
  return useQuery({
    queryKey: k.users(q),
    queryFn: () => gw.get("/api/v1/users", { q }),
    enabled: q.trim().length > 0,
  });
}

// ═══════════════════════════════════════════════ 写

/** 写完一律刷新网关的全部查询：服务、工具、授权、Key 互相牵连，逐个维护失效关系不值得 */
function useDone() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: [ROOT] });
    // 编辑器的工具目录来自 Atlas（读网关的元数据，有缓存）
    void qc.invalidateQueries({ queryKey: ["tools"] });
  };
}

function useGwMutation<I, O>(fn: (input: I) => Promise<O>) {
  const done = useDone();
  return useMutation({ mutationFn: fn, onSuccess: done });
}

/** 登记前发现工具（不写库） */
export function useGwDiscover() {
  return useMutation({
    mutationFn: (body: DiscoverIn) =>
      gw.post("/api/v1/discover", body),
  });
}

export function useCreateGwService() {
  return useGwMutation((body: ServiceIn) => gw.post("/api/v1/services", body));
}

export function useGwServiceActions(name: string) {
  const base = `/api/v1/services/${name}` as const;
  return {
    patch: useGwMutation((body: ServicePatch) =>
      gw.patch(base, body),
    ),
    connection: useGwMutation((body: ConnectionIn) =>
      gw.put(`${base}/connection`, body),
    ),
    credential: useGwMutation((body: GwCredentialIn) => gw.put(`${base}/credential`, body)),
    setEnabled: useGwMutation((on: boolean) => gw.post(`${base}/${on ? "enable" : "disable"}`)),
    refresh: useGwMutation(() => gw.post(`${base}/refresh`)),
    test: useMutation({ mutationFn: () => gw.post(`${base}/test`) }),
    rediscover: useMutation({
      mutationFn: (descriptor: string | null) => gw.post(`${base}/rediscover`, { descriptor }),
    }),
    importTools: useGwMutation((body: ImportIn) =>
      gw.post(`${base}/import`, body),
    ),
  };
}

export function useGwToolActions(service: string) {
  const base = `/api/v1/services/${service}/tools` as const;
  return {
    add: useGwMutation((body: GwToolIn) => gw.post(base, body)),
    update: useGwMutation(
      (input: { tool: string } & Omit<ToolPatch, "mapping"> & { mapping?: GwRestMapping }) => {
        const { tool, ...body } = input;
        return gw.patch(`${base}/${tool}`, body);
      },
    ),
    remove: useGwMutation((tool: string) => gw.del(`${base}/${tool}`)),
    setEnabled: useGwMutation((input: { tool: string; on: boolean }) =>
      gw.post(`${base}/${input.tool}/${input.on ? "enable" : "disable"}`),
    ),
    // 试调不改网关的数据，不用刷新
    call: useMutation({
      mutationFn: (input: { tool: string; key_id: string; arguments: Record<string, unknown> }) =>
        gw.post(`${base}/${input.tool}/call`, { key_id: input.key_id, arguments: input.arguments }),
    }),
  };
}

export function useGwGrantActions(service: string) {
  const base = `/api/v1/services/${service}` as const;
  return {
    set: useGwMutation((input: GrantIn & { key_id: string }) =>
      gw.put(`${base}/grants/${input.key_id}`, { scope: input.scope, tools: input.tools }),
    ),
    revoke: useGwMutation((keyId: string) => gw.del(`${base}/grants/${keyId}`)),
    addOwner: useGwMutation((userId: string) => gw.post(`${base}/owners`, { user_id: userId })),
    removeOwner: useGwMutation((userId: string) => gw.del(`${base}/owners/${userId}`)),
  };
}

export function useGwMyKeyActions() {
  return {
    apply: useGwMutation(() => gw.post("/api/v1/keys/me")),
    reset: useGwMutation(() => gw.post("/api/v1/keys/me/reset")),
    setBlocked: useGwMutation((blocked: boolean) => gw.post(`/api/v1/keys/me/${blocked ? "block" : "unblock"}`)),
    remove: useGwMutation(() => gw.del("/api/v1/keys/me")),
  };
}

export function useGwKeyActions() {
  return {
    createClient: useGwMutation((body: ClientKeyIn) =>
      gw.post("/api/v1/client-keys", body),
    ),
    act: useGwMutation((input: { id: string; action: "reset" | "block" | "unblock" }) =>
      gw.post(`/api/v1/keys/${input.id}/${input.action}`),
    ),
    remove: useGwMutation((id: string) => gw.del(`/api/v1/keys/${id}`)),
    /** 一次给一把 Key 配多个服务：只改列出来的；scope none = 收回 */
    setGrants: useGwMutation(
      (input: KeyGrantsIn & { id: string }) =>
        gw.put(`/api/v1/keys/${input.id}/grants`, { grants: input.grants }),
    ),
  };
}

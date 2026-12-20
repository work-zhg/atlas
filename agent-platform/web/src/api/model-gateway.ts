"use client";

/**
 * 模型平台（atlas-modelgateway，agent-platform/doc/design/model-gateway-design.html）的管理端接口。
 *
 *   账号         公司在各供应商的账号：地址、密钥、出网方式；状态、余额            管理员
 *   模型         对外的模型名 + 线路（哪个账号、上游叫什么、优先级、权重、参数写法）、
 *                支持的接口、登记的参数、能力、价格                                管理员
 *   授权         私有模型授权给用户、部门（可含下级）                              管理员
 *   我的 Key     一人可以多把：用途名、模型、月预算、每分钟次数、到期              所有人
 *   Key 管理     全部个人 Key 和客户端 Key：分配模型、限额、停用                   管理员
 *   调用记录     每次调用一条：走了哪些线路、用量、花费                            个人看自己的，管理员看全部
 *   模型市场     平台提供的模型：添加到本企业就能用（上游由平台维护）；添加、移除    看所有人，改管理员
 *
 * ★ 调用经模型网关（/llm），不经这里；浏览器经网关同源调管理端（lib/http.ts 的 MODEL_GATEWAY_API_BASE）。
 * ★ 金额是后端的 Decimal，JSON 里是字符串：显示时用 money() 转。
 */
import { type GenericKey, INTERFACE_LABEL, type ParamSpec } from "@atlas/model-params-ui";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { modelGatewayHttp as gw } from "@/lib/http";

// ═══════════════════════════════════════════════ 类型（平台 api/schemas.py）

export type MgVisibility = "public" | "private";
/** 模型支持的接口：对话、向量、重排（登记了才能调） */
export type MgKind = "chat" | "embedding" | "rerank";
/** 线路 / 账号状态：正常、冷却中（限流、过载后歇一会）、异常（密钥失效、欠费）、已停用 */
export type MgHealth = "ok" | "cooling" | "abnormal" | "disabled";

export interface MgMe {
  uid: string;
  can_manage: boolean;
  /** 模型网关对外的地址（Anthropic 格式的 base_url；OpenAI 格式加 /v1）；空 = 还没对外开放 */
  gateway_url: string | null;
}

export interface MgProvider {
  code: string;
  name: string;
  /** 提供哪些格式（anthropic / openai / google），第一个是推荐的 */
  formats: string[];
  /** 各格式的默认地址；空串 = 必须手填 */
  endpoints: Record<string, string>;
  can_balance: boolean;
  can_list_models: boolean;
  key_optional: boolean;
  needs_endpoint: boolean;
  /** 境外供应商：一般要经出网代理 */
  overseas: boolean;
  hint: string;
}

export interface MgAccount {
  id: string;
  name: string;
  provider: string;
  provider_name: string;
  endpoints: Record<string, string>;
  secret_masked: string | null;
  egress: "direct" | "proxy";
  first_content_timeout_s: number | null;
  balance_alert: string | null;
  balance: string | null;
  balance_at: string | null;
  remark: string;
  enabled: boolean;
  status: MgHealth;
  issue: { kind: string; since: string; message: string } | null;
  cooling_routes: number;
  low_balance: boolean;
  routes: number;
  checked_at: string | null;
  check_error: string;
  created_by: string;
  created_at: string;
}

export interface MgAccountIn {
  name: string;
  provider: string;
  endpoints: Record<string, string>;
  /** 新建必填（自部署可空）；修改时不传 = 不改 */
  secret?: string | null;
  egress: "direct" | "proxy";
  first_content_timeout_s?: number | null;
  balance_alert?: number | null;
  remark: string;
  enabled?: boolean;
}

export interface MgProbe {
  ok: boolean;
  steps: { name: string; ok: boolean; message: string }[];
  upstream_models: string[] | null;
  balance: string | null;
}

export interface MgCaps {
  /** 支持哪些接口（至少一个） */
  interfaces: MgKind[];
  vision: boolean;
  tools: boolean;
  thinking: "none" | "optional" | "always_on";
  context_window: number | null;
  max_output: number | null;
  /** 登记的参数：登记了什么，调用方就能传什么（模型网关 shared/params.py） */
  params: ParamSpec[];
  /** 历史里同一个上游模型产生的思考块：带回 / 去掉 */
  history_thinking: "keep" | "strip";
  /** 关闭思考时力度最高到多少；null = 不限 */
  off_max_effort: string | null;
}

/** 登记模型、加线路时要的：通用参数、可选的参数写法 */
export interface MgParamCatalog {
  generic: GenericKey[];
  styles: MgParamStyle[];
}

export interface MgParamStyle {
  code: string;
  name: string;
  description: string;
  base: string | null;
  templates: Record<string, unknown>;
  builtin: boolean;
}

/** 元 / 百万 token */
export interface MgPrice {
  input: string | number;
  cache_hit: string | number;
  output: string | number;
}

export interface MgRoute {
  id: string;
  account_id: string;
  account_name: string;
  provider: string;
  upstream_model: string;
  priority: number;
  weight: number;
  /** 参数写法（编码） */
  param_style: string;
  status: MgHealth;
}

export interface MgRouteIn {
  account_id: string;
  /** 空 = 和模型名一样 */
  upstream_model: string;
  priority: number;
  weight: number;
  /** 参数写法；空 = 账号供应商的默认写法 */
  param_style: string;
}

export interface MgGrant {
  id: string;
  subject_type: "user" | "dept" | string;
  subject_id: string;
  subject_name: string;
  permission: string;
  include_sub: boolean;
}

export interface MgGrantIn {
  subject_type: "user" | "dept";
  subject_id: string;
  include_sub: boolean;
}

export interface MgModel {
  id: string;
  name: string;
  display_name: string;
  visibility: MgVisibility;
  description: string;
  caps: MgCaps;
  price: MgPrice;
  enabled: boolean;
  /** available；degraded = 首选线路不可用，走备用；unavailable；disabled */
  status: "available" | "degraded" | "unavailable" | "disabled";
  /** 管理员才有 */
  routes: MgRoute[];
  /** 普通用户看：public = 公有；granted = 授权给了你或你所在的部门 */
  access: "public" | "granted" | null;
  /** 管理员看：私有模型的授权 */
  grants: MgGrant[] | null;
  /** 多少把 Key 选了它 */
  keys: number;
  /** own 本企业登记的 / market 从模型市场添加的（能力、价格、上游改不了，没有线路） */
  source?: "own" | "market";
  market?: MgMarketAdoptionInfo | null;
}

/** 从模型市场添加的模型在本企业的情况 */
export interface MgMarketAdoptionInfo {
  adoption_id: string;
  /** listed 上架中 / delisted 已下架（照常用）/ disabled 已停用 */
  market_status: MgMarketStatus;
  delist_reason: string | null;
  adoption_enabled: boolean;
  adoption_source: MgAdoptionSource;
  rpm: number | null;
  concurrency: number | null;
}

export type MgMarketStatus = "listed" | "delisted" | "disabled";
export type MgAdoptionSource = "OPEN_DEFAULT" | "TENANT" | "OPS_OFFER" | "MIGRATED";

export const MG_ADOPTION_SOURCE: Record<MgAdoptionSource, string> = {
  OPEN_DEFAULT: "开通时自动添加",
  TENANT: "本企业添加",
  OPS_OFFER: "平台提供",
  MIGRATED: "由自己登记的转来",
};

export interface MgMarketLimit {
  /** 每分钟最多几次；null = 不限 */
  rpm: number | null;
  /** 同时最多几个请求；null = 不限 */
  concurrency: number | null;
}

/** 企业看到的市场模型：没有上游 */
export interface MgMarketModel {
  id: string;
  name: string;
  display_name: string;
  description: string;
  caps: MgCaps;
  price: MgPrice;
  status: MgMarketStatus;
  status_text: string;
  delist_reason: string | null;
  /** 每个企业的默认上限 */
  limit: MgMarketLimit;
  /** 本企业添加了没有 */
  adoption: {
    id: string;
    visibility: MgVisibility;
    enabled: boolean;
    source: MgAdoptionSource;
    created_at: string;
    limit: MgMarketLimit;
    limit_overridden: boolean;
  } | null;
}

export interface MgModelUpdate {
  display_name: string;
  visibility: MgVisibility;
  description: string;
  /** 不传 = 新建时只登记对话接口、不登记参数 / 修改时不改 */
  caps?: MgCaps | null;
  price: { input: number; cache_hit: number; output: number };
  enabled: boolean;
  routes: MgRouteIn[];
}

export interface MgModelIn extends MgModelUpdate {
  name: string;
  grants: MgGrantIn[];
}

export type MgKeyStatus = "pending" | "active" | "blocked";

export interface MgKeyModel {
  name: string;
  display_name: string;
  /** ok；disabled = 模型停用；revoked = 授权已收回；missing = 模型已删除 */
  state: "ok" | "disabled" | "revoked" | "missing";
}

export interface MgKey {
  id: string;
  key_type: "user" | "client";
  label: string;
  /** 个人 Key 是持有人，客户端 Key 是对象名称 */
  name: string;
  user_id: string | null;
  client_type: string | null;
  client_code: string | null;
  models: MgKeyModel[];
  status: MgKeyStatus;
  block_reason: string;
  masked: string | null;
  monthly_budget: string | null;
  rpm: number | null;
  expires_at: string | null;
  spent_this_month: string;
  last_used_at: string | null;
  created_at: string;
  rotated_at: string | null;
}

export interface MgKeyWithSecret extends MgKey {
  /** 原文：只在新建、重置时返回一次 */
  secret: string | null;
}

export interface MgKeyIn {
  label: string;
  models: string[];
  monthly_budget: number | null;
  rpm: number | null;
  expires_at: string | null;
}

export interface MgClientType {
  code: string;
  apps: string[];
  default_public: boolean;
}

export interface MgAttempt {
  route: string;
  account: string;
  provider: string;
  upstream_model: string;
  path: string;
  outcome: string;
  message: string;
  ms: number;
  first_content_ms: number | null;
}

export interface MgCall {
  id: string;
  started_at: string;
  model: string;
  key_id: string | null;
  key_kind: string;
  session: string | null;
  entry_format: string;
  status: "ok" | "error" | "interrupted";
  error_category: string | null;
  attempts: MgAttempt[];
  first_content_ms: number | null;
  duration_ms: number;
  input_tokens: number;
  cache_write_tokens: number;
  cache_hit_tokens: number;
  output_tokens: number;
  estimated: boolean;
  cost: string;
  notes: Record<string, unknown>;
}

export interface MgCallsPage {
  data: MgCall[];
  next_before: string | null;
}

export interface MgCallSummary {
  group: string;
  label: string;
  calls: number;
  errors: number;
  input: number;
  cache_write: number;
  cache_hit: number;
  output: number;
  cost: string;
}

export interface MgCallFilter {
  scope: "mine" | "all";
  model?: string;
  status?: string;
  key_id?: string;
  since?: string;
  until?: string;
}

export const MG_HEALTH: Record<MgHealth, { label: string; color: string }> = {
  ok: { label: "正常", color: "success" },
  cooling: { label: "冷却中", color: "warning" },
  abnormal: { label: "异常", color: "error" },
  disabled: { label: "已停用", color: "default" },
};

export const MG_MODEL_STATUS: Record<MgModel["status"], { label: string; color: string; hint: string }> = {
  available: { label: "可用", color: "success", hint: "" },
  degraded: { label: "走备用线路", color: "warning", hint: "首选线路暂时不可用，调用正常，走的是其他线路" },
  unavailable: { label: "不可用", color: "error", hint: "所有线路都不可用，调用会报错" },
  disabled: { label: "已停用", color: "default", hint: "调用会返回「模型已停用」" },
};

export const MG_KEY_STATUS: Record<MgKeyStatus, { label: string; color: string }> = {
  pending: { label: "待分配模型", color: "warning" },
  active: { label: "正常", color: "success" },
  blocked: { label: "已停用", color: "default" },
};

export const MG_KEY_MODEL_STATE: Record<MgKeyModel["state"], string> = {
  ok: "",
  disabled: "模型已停用",
  revoked: "授权已收回",
  missing: "模型已删除",
};

/** 客户端类型的中文名（平台只给编码） */
export const MG_CLIENT_TYPE: Record<string, string> = { Agent: "智能体", Service: "平台服务" };

// ═══════════════════════════════════════════════ 查询

const k = {
  me: ["modelgw", "me"] as const,
  providers: ["modelgw", "providers"] as const,
  accounts: ["modelgw", "accounts"] as const,
  models: ["modelgw", "models"] as const,
  market: ["modelgw", "market"] as const,
  myKeys: ["modelgw", "keys", "me"] as const,
  keys: (q: Record<string, string | undefined>) => ["modelgw", "keys", "all", q] as const,
  clientTypes: ["modelgw", "client-types"] as const,
  calls: (f: MgCallFilter) => ["modelgw", "calls", f] as const,
  summary: (by: string, f: MgCallFilter) => ["modelgw", "calls", "summary", by, f] as const,
};

export function useMgMe() {
  return useQuery({
    queryKey: k.me,
    queryFn: () => gw.get<MgMe>("/api/v1/me"),
    staleTime: 60_000,
    // 平台没部署 / 连不上：导航里不显示「模型」，不反复重试
    retry: false,
  });
}

export function useMgProviders(enabled = true) {
  return useQuery({
    queryKey: k.providers,
    queryFn: () => gw.get<MgProvider[]>("/api/v1/providers"),
    staleTime: 10 * 60_000,
    enabled,
  });
}

export function useMgAccounts(enabled = true) {
  return useQuery({
    queryKey: k.accounts,
    queryFn: () => gw.get<MgAccount[]>("/api/v1/accounts"),
    staleTime: 10_000,
    enabled,
  });
}

export function useMgModels() {
  return useQuery({
    queryKey: k.models,
    queryFn: () => gw.get<MgModel[]>("/api/v1/models"),
    staleTime: 10_000,
    retry: 1,
  });
}

export function useMgMarket() {
  return useQuery({
    queryKey: k.market,
    queryFn: () => gw.get<MgMarketModel[]>("/api/v1/market/models"),
    staleTime: 10_000,
    retry: 1,
  });
}

/** 添加到本企业、改谁能选、在本企业停用 / 启用、移除（要模型管理员） */
export function useMgMarketActions() {
  const refresh = useRefresh();
  const adopt = useMutation({
    mutationFn: (input: { market_model_id: string; visibility: MgVisibility }) =>
      gw.post<MgMarketModel>("/api/v1/market/adoptions", input),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (input: { id: string; visibility?: MgVisibility; enabled?: boolean }) =>
      gw.patch<MgMarketModel>(`/api/v1/market/adoptions/${input.id}`, {
        visibility: input.visibility,
        enabled: input.enabled,
      }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => gw.del<{ removed: boolean }>(`/api/v1/market/adoptions/${id}`),
    onSuccess: refresh,
  });
  return { adopt, update, remove };
}

/** 市场模型给本企业的上限，给人看 */
export function marketLimitText(l: MgMarketLimit): string {
  const parts = [l.rpm ? `每分钟 ${l.rpm} 次` : "", l.concurrency ? `同时 ${l.concurrency} 个` : ""].filter(Boolean);
  return parts.length ? parts.join("、") : "不限";
}

export function useMgMyKeys() {
  return useQuery({ queryKey: k.myKeys, queryFn: () => gw.get<MgKey[]>("/api/v1/keys/me") });
}

export function useMgKeys(q: { key_type?: string; client_type?: string; status?: string; q?: string }, enabled = true) {
  return useQuery({
    queryKey: k.keys(q),
    queryFn: () => gw.get<MgKey[]>("/api/v1/keys", q),
    enabled,
  });
}

export function useMgClientTypes(enabled = true) {
  return useQuery({
    queryKey: k.clientTypes,
    queryFn: () => gw.get<MgClientType[]>("/api/v1/client-types"),
    staleTime: 10 * 60_000,
    enabled,
  });
}

export function useMgCalls(f: MgCallFilter) {
  return useInfiniteQuery({
    queryKey: k.calls(f),
    queryFn: ({ pageParam }) =>
      gw.get<MgCallsPage>("/api/v1/calls", { ...f, before: pageParam, limit: 50 }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_before,
  });
}

export function useMgCallSummary(by: "model" | "key" | "day", f: MgCallFilter) {
  return useQuery({
    queryKey: k.summary(by, f),
    queryFn: () =>
      gw.get<MgCallSummary[]>("/api/v1/calls/summary", { by, scope: f.scope, since: f.since, until: f.until }),
  });
}

// ═══════════════════════════════════════════════ 写

/** 模型、账号、Key 变了：平台的各列表、Atlas 编辑器的模型列表都要刷新 */
function useRefresh() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["modelgw"] });
    void qc.invalidateQueries({ queryKey: ["models"] });
  };
}

export function useMgAccountActions() {
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: (input: { id?: string; body: MgAccountIn }) =>
      input.id
        ? gw.put<MgAccount>(`/api/v1/accounts/${input.id}`, input.body)
        : gw.post<MgAccount>("/api/v1/accounts", input.body),
    onSuccess: refresh,
  });
  const toggle = useMutation({
    mutationFn: (input: { id: string; enabled: boolean }) =>
      gw.post<MgAccount>(`/api/v1/accounts/${input.id}/${input.enabled ? "enable" : "disable"}`),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: string) => gw.del(`/api/v1/accounts/${id}`), onSuccess: refresh });
  /** 已保存的账号：通过了顺带解除异常 */
  const test = useMutation({
    mutationFn: (input: { id: string; upstream_model?: string }) =>
      gw.post<MgProbe>(`/api/v1/accounts/${input.id}/test`, { upstream_model: input.upstream_model || null }),
    onSuccess: refresh,
  });
  /** 保存前试一下 */
  const testDraft = useMutation({
    mutationFn: (body: MgAccountIn & { upstream_model?: string }) => gw.post<MgProbe>("/api/v1/accounts/test", body),
  });
  return { save, toggle, remove, test, testDraft };
}

export function useMgModelActions() {
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: (input: { kind: "new"; body: MgModelIn } | { kind: "edit"; id: string; body: MgModelUpdate }) =>
      input.kind === "new"
        ? gw.post<MgModel>("/api/v1/models", input.body)
        : gw.put<MgModel>(`/api/v1/models/${input.id}`, input.body),
    onSuccess: refresh,
  });
  const toggle = useMutation({
    mutationFn: (input: { id: string; enabled: boolean }) =>
      gw.post<MgModel>(`/api/v1/models/${input.id}/${input.enabled ? "enable" : "disable"}`),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => gw.del<{ deleted: string; keys_updated: number }>(`/api/v1/models/${id}`),
    onSuccess: refresh,
  });
  return { save, toggle, remove };
}

/** 通用参数和参数写法（登记模型、加线路时选） */
export function useMgParamCatalog() {
  return useQuery({
    queryKey: ["model-gateway", "param-catalog"],
    queryFn: () => gw.get<MgParamCatalog>("/api/v1/param-catalog"),
    staleTime: 60_000,
  });
}

/** 模型支持的接口（中文） */
export function interfacesText(caps: Pick<MgCaps, "interfaces">): string {
  return caps.interfaces.map((i) => INTERFACE_LABEL[i]).join("、");
}

export function useMgGrantActions(id: string) {
  const refresh = useRefresh();
  const add = useMutation({
    mutationFn: (body: MgGrantIn[]) => gw.post<MgGrant[]>(`/api/v1/models/${id}/grants`, body),
    onSuccess: refresh,
  });
  const revoke = useMutation({
    mutationFn: (aclId: string) => gw.del(`/api/v1/models/${id}/grants/${aclId}`),
    onSuccess: refresh,
  });
  return { add, revoke };
}

/** 我的 Key */
export function useMgMyKeyActions() {
  const refresh = useRefresh();
  const create = useMutation({
    mutationFn: (body: MgKeyIn) => gw.post<MgKeyWithSecret>("/api/v1/keys/me", body),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (input: { id: string; body: Partial<MgKeyIn> }) => gw.put<MgKey>(`/api/v1/keys/me/${input.id}`, input.body),
    onSuccess: refresh,
  });
  const act = useMutation({
    mutationFn: (input: { id: string; action: "reset" | "block" | "unblock" }) =>
      gw.post<MgKeyWithSecret>(`/api/v1/keys/me/${input.id}/${input.action}`),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: string) => gw.del(`/api/v1/keys/me/${id}`), onSuccess: refresh });
  return { create, update, act, remove };
}

/** Key 管理（管理员）：个人 Key 只能改限额、停用、删除；客户端 Key 还能分配模型、重置 */
export function useMgKeyAdminActions() {
  const refresh = useRefresh();
  const createClient = useMutation({
    mutationFn: (body: MgKeyIn & { client_type: string; client_code: string; name: string }) =>
      gw.post<MgKey>("/api/v1/client-keys", body),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (input: { id: string; body: Partial<MgKeyIn> }) => gw.put<MgKey>(`/api/v1/keys/${input.id}`, input.body),
    onSuccess: refresh,
  });
  const reset = useMutation({ mutationFn: (id: string) => gw.post<MgKey>(`/api/v1/keys/${id}/reset`), onSuccess: refresh });
  const block = useMutation({
    mutationFn: (input: { id: string; reason: string }) => gw.post<MgKey>(`/api/v1/keys/${input.id}/block`, { reason: input.reason }),
    onSuccess: refresh,
  });
  const unblock = useMutation({ mutationFn: (id: string) => gw.post<MgKey>(`/api/v1/keys/${id}/unblock`), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (id: string) => gw.del(`/api/v1/keys/${id}`), onSuccess: refresh });
  return { createClient, update, reset, block, unblock, remove };
}

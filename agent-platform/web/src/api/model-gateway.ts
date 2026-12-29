"use client";

import type {
  AccountDraftTest,
  AccountIn,
  AdoptIn,
  AdoptionPatch,
  AdoptionSource,
  CapsIO,
  ClientKeyIn,
  GrantIn,
  Health,
  KeyIn,
  KeyModelOut,
  KeyOut,
  KeyStatus,
  KeyUpdate,
  LimitIO,
  ModelIn,
  ModelOut,
  ModelUpdate,
} from "@atlas/api-types/modelgateway";
import { INTERFACE_LABEL } from "@atlas/model-params-ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { t } from "@/i18n";
import { modelGatewayHttp as gw } from "@/lib/http";

export type {
  AccountIn as MgAccountIn,
  AccountOut as MgAccount,
  AdoptionSource as MgAdoptionSource,
  CapsIO as MgCaps,
  ClientTypeOut as MgClientType,
  GrantIn as MgGrantIn,
  GrantOut as MgGrant,
  Health as MgHealth,
  Interface as MgKind,
  KeyCapsOut as MgKeyCaps,
  KeyIn as MgKeyIn,
  KeyModelOut as MgKeyModel,
  KeyOut as MgKey,
  KeySecretOut as MgKeyWithSecret,
  KeyStatus as MgKeyStatus,
  LimitIO as MgMarketLimit,
  MarketAdoptionInfo as MgMarketAdoptionInfo,
  MarketModelOut as MgMarketModel,
  MarketStatus as MgMarketStatus,
  MeOut as MgMe,
  ModelIn as MgModelIn,
  ModelOut as MgModel,
  ModelUpdate as MgModelUpdate,
  ParamCatalogOut as MgParamCatalog,
  PriceIO as MgPrice,
  ProbeOut as MgProbe,
  ProviderOut as MgProvider,
  RouteIn as MgRouteIn,
  RouteOut as MgRoute,
  StyleOut as MgParamStyle,
  Visibility as MgVisibility,
} from "@atlas/api-types/modelgateway";

export const MG_ADOPTION_SOURCE: Record<AdoptionSource, string> = {
  OPEN_DEFAULT: t("grant.auto"),
  TENANT: t("grant.org"),
  OPS_OFFER: t("grant.platform"),
  MIGRATED: t("grant.converted"),
};

export const MG_HEALTH: Record<Health, { label: string; color: string }> = {
  ok: { label: t("common.normal"), color: "success" },
  cooling: { label: t("route.coolingDown"), color: "warning" },
  abnormal: { label: t("common.abnormal"), color: "error" },
  disabled: { label: t("common.disabled"), color: "default" },
};

export const MG_MODEL_STATUS: Record<ModelOut["status"], { label: string; color: string; hint: string }> = {
  available: { label: t("route.ok"), color: "success", hint: "" },
  degraded: { label: t("route.backup"), color: "warning", hint: t("route.backupHint") },
  unavailable: { label: t("route.down"), color: "error", hint: t("route.downHint") },
  disabled: { label: t("common.disabled"), color: "default", hint: t("route.disabledHint") },
};

export const MG_KEY_STATUS: Record<KeyStatus, { label: string; color: string }> = {
  pending: { label: t("keyState.noModels"), color: "warning" },
  active: { label: t("common.normal"), color: "success" },
  blocked: { label: t("common.disabled"), color: "default" },
};

export const MG_KEY_MODEL_STATE: Record<KeyModelOut["state"], string> = {
  ok: "",
  disabled: t("keyState.modelDisabled"),
  revoked: t("keyState.grantRevoked"),
  missing: t("keyState.modelDeleted"),
};

export const MG_CLIENT_TYPE: Record<string, string> = { Agent: t("common.agent"), Service: t("key.platformService") };

const k = {
  me: ["modelgw", "me"] as const,
  providers: ["modelgw", "providers"] as const,
  accounts: ["modelgw", "accounts"] as const,
  models: ["modelgw", "models"] as const,
  market: ["modelgw", "market"] as const,
  myKeys: ["modelgw", "keys", "me"] as const,
  keys: (q: MgKeyQuery) => ["modelgw", "keys", "all", q] as const,
  clientTypes: ["modelgw", "client-types"] as const,
};

export function useMgMe() {
  return useQuery({
    queryKey: k.me,
    queryFn: () => gw.get("/api/v1/me"),
    staleTime: 60_000,
    retry: false,
  });
}

export function useMgProviders(enabled = true) {
  return useQuery({
    queryKey: k.providers,
    queryFn: () => gw.get("/api/v1/providers"),
    staleTime: 10 * 60_000,
    enabled,
  });
}

export function useMgAccounts(enabled = true) {
  return useQuery({
    queryKey: k.accounts,
    queryFn: () => gw.get("/api/v1/accounts"),
    staleTime: 10_000,
    enabled,
  });
}

export function useMgModels() {
  return useQuery({
    queryKey: k.models,
    queryFn: async () => (await gw.get("/api/v1/models")) as ModelOut[],
    staleTime: 10_000,
    retry: 1,
  });
}

export function useMgMarket() {
  return useQuery({
    queryKey: k.market,
    queryFn: () => gw.get("/api/v1/market/models"),
    staleTime: 10_000,
    retry: 1,
  });
}

export function useMgMarketActions() {
  const refresh = useRefresh();
  const adopt = useMutation({
    mutationFn: (input: AdoptIn) =>
      gw.post("/api/v1/market/adoptions", input),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (input: AdoptionPatch & { id: string }) =>
      gw.patch(`/api/v1/market/adoptions/${input.id}`, {
        visibility: input.visibility,
        enabled: input.enabled,
      }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => gw.del(`/api/v1/market/adoptions/${id}`),
    onSuccess: refresh,
  });
  return { adopt, update, remove };
}

export function marketLimitText(l: LimitIO): string {
  const parts = [l.rpm ? t("limit.rpm", { rpm: l.rpm }) : "", l.concurrency ? t("limit.concurrency", { concurrency: l.concurrency }) : ""].filter(Boolean);
  return parts.length ? parts.join(t("common.listSeparator")) : t("common.unlimited");
}

export function useMgMyKeys() {
  return useQuery({ queryKey: k.myKeys, queryFn: () => gw.get("/api/v1/keys/me") });
}

export interface MgKeyQuery {
  key_type?: KeyOut["key_type"];
  client_type?: string;
  status?: KeyStatus;
  q?: string;
  limit: number;
  offset: number;
}

export function useMgKeys(q: MgKeyQuery, enabled = true) {
  return useQuery({
    queryKey: k.keys(q),
    queryFn: () => gw.get("/api/v1/keys", { ...q }),
    placeholderData: (prev) => prev,
    enabled,
  });
}

export function useMgClientTypes(enabled = true) {
  return useQuery({
    queryKey: k.clientTypes,
    queryFn: () => gw.get("/api/v1/client-types"),
    staleTime: 10 * 60_000,
    enabled,
  });
}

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
    mutationFn: (input: { id?: string; body: AccountIn }) =>
      input.id
        ? gw.put(`/api/v1/accounts/${input.id}`, input.body)
        : gw.post("/api/v1/accounts", input.body),
    onSuccess: refresh,
  });
  const toggle = useMutation({
    mutationFn: (input: { id: string; enabled: boolean }) =>
      gw.post(`/api/v1/accounts/${input.id}/${input.enabled ? "enable" : "disable"}`),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: string) => gw.del(`/api/v1/accounts/${id}`), onSuccess: refresh });
  const test = useMutation({
    mutationFn: (input: { id: string; upstream_model?: string }) =>
      gw.post(`/api/v1/accounts/${input.id}/test`, { upstream_model: input.upstream_model || null }),
    onSuccess: refresh,
  });
  const testDraft = useMutation({
    mutationFn: (body: AccountDraftTest) => gw.post("/api/v1/accounts/test", body),
  });
  return { save, toggle, remove, test, testDraft };
}

export function useMgModelActions() {
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: (input: { kind: "new"; body: ModelIn } | { kind: "edit"; id: string; body: ModelUpdate }) =>
      input.kind === "new"
        ? gw.post("/api/v1/models", input.body)
        : gw.put(`/api/v1/models/${input.id}`, input.body),
    onSuccess: refresh,
  });
  const toggle = useMutation({
    mutationFn: (input: { id: string; enabled: boolean }) =>
      gw.post(`/api/v1/models/${input.id}/${input.enabled ? "enable" : "disable"}`),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => gw.del(`/api/v1/models/${id}`),
    onSuccess: refresh,
  });
  return { save, toggle, remove };
}

export function useMgParamCatalog() {
  return useQuery({
    queryKey: ["model-gateway", "param-catalog"],
    queryFn: () => gw.get("/api/v1/param-catalog"),
    staleTime: 60_000,
  });
}

export function interfacesText(caps: Pick<CapsIO, "interfaces">): string {
  return caps.interfaces.map((i) => INTERFACE_LABEL[i]).join(t("common.listSeparator"));
}

export function useMgGrantActions(id: string) {
  const refresh = useRefresh();
  const add = useMutation({
    mutationFn: (body: GrantIn[]) => gw.post(`/api/v1/models/${id}/grants`, body),
    onSuccess: refresh,
  });
  const revoke = useMutation({
    mutationFn: (aclId: string) => gw.del(`/api/v1/models/${id}/grants/${aclId}`),
    onSuccess: refresh,
  });
  return { add, revoke };
}

export function useMgMyKeyActions() {
  const refresh = useRefresh();
  const create = useMutation({
    mutationFn: (body: KeyIn) => gw.post("/api/v1/keys/me", body),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (input: { id: string; body: KeyUpdate }) => gw.put(`/api/v1/keys/me/${input.id}`, input.body),
    onSuccess: refresh,
  });
  const reset = useMutation({ mutationFn: (id: string) => gw.post(`/api/v1/keys/me/${id}/reset`), onSuccess: refresh });
  const setBlocked = useMutation({
    mutationFn: (input: { id: string; blocked: boolean }) =>
      gw.post(`/api/v1/keys/me/${input.id}/${input.blocked ? "block" : "unblock"}`),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: string) => gw.del(`/api/v1/keys/me/${id}`), onSuccess: refresh });
  return { create, update, reset, setBlocked, remove };
}

export function useMgKeyAdminActions() {
  const refresh = useRefresh();
  const createClient = useMutation({
    mutationFn: (body: ClientKeyIn) =>
      gw.post("/api/v1/client-keys", body),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: (input: { id: string; body: KeyUpdate }) => gw.put(`/api/v1/keys/${input.id}`, input.body),
    onSuccess: refresh,
  });
  const reset = useMutation({ mutationFn: (id: string) => gw.post(`/api/v1/keys/${id}/reset`), onSuccess: refresh });
  const block = useMutation({
    mutationFn: (input: { id: string; reason: string }) => gw.post(`/api/v1/keys/${input.id}/block`, { reason: input.reason }),
    onSuccess: refresh,
  });
  const unblock = useMutation({ mutationFn: (id: string) => gw.post(`/api/v1/keys/${id}/unblock`), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (id: string) => gw.del(`/api/v1/keys/${id}`), onSuccess: refresh });
  return { createClient, update, reset, block, unblock, remove };
}

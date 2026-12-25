"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http, knowledgeHttp } from "@/lib/http";

export const SETTINGS_MANAGE = "settings:manage";

export type { ServiceModelOut as ServiceModel, TenantSettingsOut as TenantSettings } from "@atlas/api-types/agent";
export type { CapacityOut as KbCapacity } from "@atlas/api-types/knowledge";

const k = {
  settings: ["tenant-settings"] as const,
  kb: ["tenant-settings", "kb-capacity"] as const,
  serviceModels: ["tenant-settings", "service-models"] as const,
};

export function useTenantSettings() {
  return useQuery({ queryKey: k.settings, queryFn: () => http.get("/v1/tenant-settings") });
}

export function useKbCapacity() {
  return useQuery({ queryKey: k.kb, queryFn: () => knowledgeHttp.get("/v1/capacity"), retry: false });
}

export function useServiceModels(enabled = true) {
  return useQuery({
    queryKey: k.serviceModels,
    queryFn: () => http.get("/v1/service-models"),
    enabled,
  });
}

export function useServiceModelActions() {
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: k.serviceModels });
  const set = useMutation({
    mutationFn: (input: { purpose: string; client_type: string; client_code: string; model: string }) =>
      http.put(`/v1/service-models/${input.purpose}`, {
        client_type: input.client_type,
        client_code: input.client_code,
        model: input.model,
      }),
    onSuccess: refresh,
  });
  const clear = useMutation({
    mutationFn: (purpose: string) => http.del(`/v1/service-models/${purpose}`),
    onSuccess: refresh,
  });
  return { set, clear };
}

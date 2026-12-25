"use client";

import type { ModelInfo, ModelListResponse } from "@atlas/api-types/agent";
import { useQuery } from "@tanstack/react-query";

import { useAtlasHttp } from "../client";
import { qk } from "./keys";

export function useAgentModels(agentId: string | undefined, enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: [...qk.models, agentId ?? ""],
    queryFn: () => http.get("/v1/models", { agent_id: agentId }),
    enabled: Boolean(agentId) && enabled,
    staleTime: 60_000,
  });
}

export function selectableModels(res: ModelListResponse | undefined) {
  if (!res || (res.key && res.key.status !== "active")) return [];
  return res.data.filter((m) => m.selectable);
}

export function resolveModel(picked: string | null, preferred: string, models: ModelInfo[]) {
  if (picked) return { model: picked, replaced: undefined };
  const current = models.find((m) => m.model === preferred);
  const fallback = models.find((m) => m.is_available);
  if (current && !current.is_available && fallback) return { model: fallback.model, replaced: current };
  return { model: preferred, replaced: undefined };
}

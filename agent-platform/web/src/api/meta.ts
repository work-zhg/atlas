"use client";

import type { CatalogPreviewSet } from "@atlas/api-types/agent";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { http } from "@/lib/http";
import { qk } from "./keys";

export type { ModelKeyOut as ModelKeyInfo } from "@atlas/api-types/agent";

export function useModels(ctx: { agentId?: string } = {}) {
  return useQuery({
    queryKey: [...qk.models, ctx.agentId ?? ""],
    queryFn: () =>
      http.get("/v1/models", ctx.agentId ? { agent_id: ctx.agentId } : undefined),
    staleTime: 60_000,
  });
}

export type { McpSubjectOut as McpSubjectInfo, ToolListResponse } from "@atlas/api-types/agent";

export function useTools(ctx: { agentId?: string; authSubject?: "user" | "agent" } = {}) {
  return useQuery({
    queryKey: [...qk.tools, ctx.agentId ?? "", ctx.agentId ? "" : (ctx.authSubject ?? "")],
    queryFn: () =>
      http.get(
        "/v1/tools",
        ctx.agentId ? { agent_id: ctx.agentId } : { auth_subject: ctx.authSubject },
      ),
    staleTime: 60_000,
  });
}

export type {
  CatalogPreviewSet,
  KnowledgeListResponse,
  KnowledgeSetInfo,
  KnowledgeSubjectOut as KnowledgeSubjectInfo,
  SpecLimitsOut as SpecLimits,
} from "@atlas/api-types/agent";

export function useKnowledgeSets(ctx: { agentId?: string; authSubject?: "user" | "agent" } = {}) {
  return useQuery({
    queryKey: [...qk.knowledgeSets, ctx.agentId ?? "", ctx.agentId ? "" : (ctx.authSubject ?? "")],
    queryFn: () =>
      http.get(
        "/v1/knowledge-sets",
        ctx.agentId ? { agent_id: ctx.agentId } : { auth_subject: ctx.authSubject },
      ),
    staleTime: 60_000,
  });
}

export function useSpecLimits() {
  return useQuery({
    queryKey: ["spec-limits"],
    queryFn: () => http.get("/v1/spec-limits"),
    staleTime: 60_000,
  });
}

export function useCatalogPreview(sets: CatalogPreviewSet[], kind: "native" | "cli" = "native", enabled = true) {
  return useQuery({
    queryKey: ["knowledge-catalog-preview", kind, sets],
    queryFn: () => http.post("/v1/knowledge-sets/catalog-preview", { kind, sets }),
    enabled: enabled && sets.length > 0,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}

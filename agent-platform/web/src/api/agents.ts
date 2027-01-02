"use client";

import type { AgentDraftIn, AgentGrantCreate, AgentGrantPatch } from "@atlas/api-types/agent";
import { ApiError } from "@atlas/web-core";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";
import { qk } from "./keys";
import type {
  Agent,
  AgentCreate,
  AgentStatus,
  AgentUpdate,
  AuthSubject,
  Page,
} from "./types";

export interface AgentListParams {
  q?: string;
  status?: AgentStatus | "all";
  model?: string;
  scope?: "mine" | "shared";
  limit?: number;
}

export function useAgents(params: AgentListParams = {}, enabled = true) {
  const { q, status, model, scope, limit = 200 } = params;
  return useQuery({
    queryKey: [...qk.agents.list(status), { q, model, scope, limit }],
    enabled,
    queryFn: async (): Promise<Page<Agent>> => {
      const data: Agent[] = [];
      let cursor: string | undefined;
      do {
        const page = await http.get("/v1/agents", {
          q,
          status: status === "all" ? undefined : status,
          model,
          scope,
          limit,
          cursor,
        });
        data.push(...page.data);
        cursor = page.next_cursor ?? undefined;
      } while (cursor);
      return { data };
    },
  });
}

export function useAgentSearch(q: string) {
  return useQuery({
    queryKey: [...qk.agents.list("all"), "search", q],
    queryFn: async () => (await http.get("/v1/agents", { q, limit: 50 })).data,
    placeholderData: (prev) => prev,
  });
}

export function useAgent(agentId: string | undefined) {
  return useQuery({
    queryKey: qk.agents.detail(agentId ?? ""),
    queryFn: () => http.get(`/v1/agents/${agentId}`),
    enabled: Boolean(agentId),
  });
}

export function useAgentVersions(agentId: string | undefined) {
  return useInfiniteQuery({
    queryKey: qk.agents.versions(agentId ?? ""),
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam }) => http.get(`/v1/agents/${agentId}/versions`, { cursor: pageParam }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: Boolean(agentId),
  });
}

export function useAgentVersionDetail(agentId: string) {
  return useMutation({
    mutationFn: (version: number) =>
      http.get(`/v1/agents/${agentId}/versions/${version}`),
  });
}

export function useCreateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentCreate) => http.post("/v1/agents", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

export function useUpdateAgent(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentUpdate) => http.patch(`/v1/agents/${agentId}`, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

export function useSetAgentStatus(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (status: AgentStatus) =>
      http.post(`/v1/agents/${agentId}/status`, { status }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

export function useSetAuthSubject(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (auth_subject: AuthSubject) =>
      http.put(`/v1/agents/${agentId}/auth-subject`, { auth_subject }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

export function useAgentIdentity(agentId: string | undefined) {
  return useQuery({
    queryKey: ["agents", "identity", agentId ?? ""],
    queryFn: () => http.get(`/v1/agents/${agentId}/identity`),
    enabled: Boolean(agentId),
  });
}

export type { AgentGrantsOut as AgentGrants, GrantInfo as AgentGrant, GrantLevel as AgentLevel } from "@atlas/api-types/agent";

export function useAgentGrants(agentId: string | undefined) {
  return useQuery({
    queryKey: ["agents", "grants", agentId ?? ""],
    queryFn: () => http.get(`/v1/agents/${agentId}/grants`),
    enabled: Boolean(agentId),
  });
}

export const agentGrantsApi = {
  add: (agentId: string, body: AgentGrantCreate) => http.post(`/v1/agents/${agentId}/grants`, body),
  update: (agentId: string, aclId: string, body: AgentGrantPatch) =>
    http.patch(`/v1/agents/${agentId}/grants/${aclId}`, body),
  revoke: (agentId: string, aclId: string) => http.del(`/v1/agents/${agentId}/grants/${aclId}`),
};

export type { AgentTemplateOut as AgentTemplate } from "@atlas/api-types/agent";

export function useAgentTemplates(enabled = true) {
  return useQuery({
    queryKey: ["agents", "templates"],
    queryFn: () => http.get("/v1/agents/templates"),
    enabled,
    staleTime: 5 * 60_000,
  });
}

const SETUP_POLL_MS = 3_000;

export function useDefaultAgent({ waiting = false }: { waiting?: boolean } = {}) {
  return useQuery({
    queryKey: ["agents", "default"],
    queryFn: async () => {
      try {
        return await http.get("/v1/agents/default");
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    refetchInterval: (q) => (waiting && !q.state.data ? SETUP_POLL_MS : false),
    staleTime: 60_000,
  });
}

export function useSetDefaultAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (agentId: string | null) => http.put("/v1/agents/default", { agent_id: agentId }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["agents", "default"] }),
  });
}

export const agentDraftApi = {
  save: (agentId: string, spec: AgentDraftIn["spec"], rev: number) =>
    http.put(`/v1/agents/${agentId}/draft`, { spec, rev }),
  discard: (agentId: string, rev: number) => http.del(`/v1/agents/${agentId}/draft`, { rev }),
  publish: (agentId: string, note: string, rev: number) =>
    http.post(`/v1/agents/${agentId}/publish`, { note, rev }),
  previewThread: (agentId: string) => http.post(`/v1/agents/${agentId}/preview-thread`),
};

export type { AgentEditorOut as AgentEditor } from "@atlas/api-types/agent";

export const agentEditingApi = {
  heartbeat: (agentId: string) => http.post(`/v1/agents/${agentId}/editing`),
  leave: (agentId: string) => http.del(`/v1/agents/${agentId}/editing`),
};

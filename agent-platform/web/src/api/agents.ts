"use client";

import { ApiError } from "@atlas/web-core";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";
import { qk } from "./keys";
import type {
  Agent,
  AgentCreate,
  AgentDetail,
  AgentIdentity,
  AgentStatus,
  AgentUpdate,
  AgentVersion,
  AgentVersionDetail,
  AuthSubject,
  Page,
  Thread,
} from "./types";

export interface AgentListParams {
  q?: string;
  status?: AgentStatus | "all";
  model?: string;
  /** mine = 我创建的；shared = 共享给我的 */
  scope?: "mine" | "shared";
  /** 每页几个（≤200） */
  limit?: number;
}

/**
 * 看得到的智能体：跟着 next_cursor 一页页取全。原先只取一页（100 个），看得到的超过 100 个时，
 * 最早建的常用智能体（部门助手、制度问答）从列表和选择器里消失（多人验证 2026-12-14 #9）。
 */
export function useAgents(params: AgentListParams = {}) {
  const { q, status, model, scope, limit = 200 } = params;
  return useQuery({
    queryKey: [...qk.agents.list(status), { q, model, scope, limit }],
    queryFn: async (): Promise<Page<Agent>> => {
      const data: Agent[] = [];
      let cursor: string | undefined;
      do {
        const page = await http.get<Page<Agent>>("/v1/agents", {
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

/** 下拉框里按名字搜智能体：只取一页（匹配的前 50 个），更多的靠输入关键字缩小 */
export function useAgentSearch(q: string) {
  return useQuery({
    queryKey: [...qk.agents.list("all"), "search", q],
    queryFn: async () => (await http.get<Page<Agent>>("/v1/agents", { q, limit: 50 })).data,
    placeholderData: (prev) => prev,
  });
}

export function useAgent(agentId: string | undefined) {
  return useQuery({
    queryKey: qk.agents.detail(agentId ?? ""),
    queryFn: () => http.get<AgentDetail>(`/v1/agents/${agentId}`),
    enabled: Boolean(agentId),
  });
}

export function useAgentVersions(agentId: string | undefined) {
  return useInfiniteQuery({
    queryKey: qk.agents.versions(agentId ?? ""),
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      http.get<Page<AgentVersion>>(`/v1/agents/${agentId}/versions`, { cursor: pageParam }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: Boolean(agentId),
  });
}

/** 取某一版的配置（恢复成草稿时才取：一份可能几十 KB）。 */
export function useAgentVersionDetail(agentId: string) {
  return useMutation({
    mutationFn: (version: number) =>
      http.get<AgentVersionDetail>(`/v1/agents/${agentId}/versions/${version}`),
  });
}

export function useCreateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentCreate) => http.post<AgentDetail>("/v1/agents", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

/**
 * 保存 = 新建版本，不是就地覆盖（§5.4）。
 * 历史 run 仍指向旧版本快照，所以详情和版本列表都要失效。
 */
export function useUpdateAgent(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentUpdate) => http.patch<AgentDetail>(`/v1/agents/${agentId}`, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

/** 归档/启用。★ 是软删除语义 —— 物理删除会毁掉历史 run 的可复现性。 */
export function useSetAgentStatus(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (status: AgentStatus) =>
      http.post<AgentDetail>(`/v1/agents/${agentId}/status`, { status }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

/** 切换权限类型（只有所有者）：只影响之后新建的会话轮次，进行中的不变。 */
export function useSetAuthSubject(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (auth_subject: AuthSubject) =>
      http.put<AgentDetail>(`/v1/agents/${agentId}/auth-subject`, { auth_subject }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.agents.all }),
  });
}

/** 「身份」：数字员工、权限类型、所配知识库它能不能读（数字员工设计 §6.1）。 */
export function useAgentIdentity(agentId: string | undefined) {
  return useQuery({
    queryKey: ["agents", "identity", agentId ?? ""],
    queryFn: () => http.get<AgentIdentity>(`/v1/agents/${agentId}/identity`),
    enabled: Boolean(agentId),
  });
}

// ---------- 共享（用户中心数据权限 AtlasAgent，数字员工设计 §8.1）

export type AgentLevel = "READ" | "WRITE" | "OWNER";

export interface AgentGrant {
  id: string;
  permission: AgentLevel;
  subject: {
    type: "USER" | "DEPT";
    id: string;
    name?: string;
    account?: string;
    status?: string;
    user_type?: "human" | "digital";
  };
  include_sub: boolean;
}

export interface AgentGrants {
  data: AgentGrant[];
  my_level: AgentLevel;
}

export function useAgentGrants(agentId: string | undefined) {
  return useQuery({
    queryKey: ["agents", "grants", agentId ?? ""],
    queryFn: () => http.get<AgentGrants>(`/v1/agents/${agentId}/grants`),
    enabled: Boolean(agentId),
  });
}

export const agentGrantsApi = {
  add: (
    agentId: string,
    body: { level: AgentLevel; subjects: { type: "user" | "dept"; id: string }[]; include_sub: boolean },
  ) => http.post(`/v1/agents/${agentId}/grants`, body),
  update: (agentId: string, aclId: string, body: { level?: AgentLevel; include_sub?: boolean }) =>
    http.patch(`/v1/agents/${agentId}/grants/${aclId}`, body),
  revoke: (agentId: string, aclId: string) => http.del(`/v1/agents/${agentId}/grants/${aclId}`),
};

// ---------- 默认智能体（租户设置 tenant.default_agent；首页输入框默认用它）

/** 没设、没启用、或我看不到它 → null（首页退回让用户自己选） */
/** 创建智能体的起点（GET /v1/agents/templates，后端 services/agent_templates.py）。
 *  默认值都在后端；spec.model.model 为空，建的时候填上这个企业能用的模型。 */
export interface AgentTemplate {
  id: string;
  name: string;
  description: string;
  avatar_key: string;
  spec: AgentCreate["spec"];
}

export function useAgentTemplates(enabled = true) {
  return useQuery({
    queryKey: ["agents", "templates"],
    queryFn: () => http.get<AgentTemplate[]>("/v1/agents/templates"),
    enabled,
    // 运营改了通用助手要能看到，不用太实时
    staleTime: 5 * 60_000,
  });
}

export function useDefaultAgent() {
  return useQuery({
    queryKey: ["agents", "default"],
    queryFn: async () => {
      try {
        return await http.get<AgentDetail>("/v1/agents/default");
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    staleTime: 60_000,
  });
}

/** 设为默认（只有租户管理员：settings:manage）。agentId 为 null = 取消默认 */
export function useSetDefaultAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (agentId: string | null) => http.put("/v1/agents/default", { agent_id: agentId }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["agents", "default"] }),
  });
}

// ---------- 草稿 / 发布 / 调试预览（编辑页：修改自动存草稿，发布后新对话才用）

/**
 * rev：编辑器载入时（或上次保存后）的编辑版本 draft_rev。这期间别人存过草稿或发布了 →
 * 409 draft_conflict（多人同时编辑不互相覆盖）。保存成功回新的编辑版本。
 */
export const agentDraftApi = {
  save: (agentId: string, spec: unknown, rev: number) =>
    http.put<{ rev: number }>(`/v1/agents/${agentId}/draft`, { spec, rev }),
  discard: (agentId: string, rev: number) => http.del<void>(`/v1/agents/${agentId}/draft?rev=${rev}`),
  publish: (agentId: string, note: string, rev: number) =>
    http.post<AgentDetail>(`/v1/agents/${agentId}/publish`, { note, rev }),
  /** 调试预览用的会话：不进会话列表，每一轮按草稿运行 */
  previewThread: (agentId: string) => http.post<Thread>(`/v1/agents/${agentId}/preview-thread`),
};

/** 也开着这个智能体编辑器的人（不含自己）；seen_s：多少秒前还在 */
export interface AgentEditor {
  user_id: string;
  name: string;
  seen_s: number;
}

/** 编辑器开着时的心跳（60 秒没心跳算离开）、关掉时离开 */
export const agentEditingApi = {
  heartbeat: (agentId: string) => http.post<{ editors: AgentEditor[] }>(`/v1/agents/${agentId}/editing`),
  leave: (agentId: string) => http.del<void>(`/v1/agents/${agentId}/editing`),
};

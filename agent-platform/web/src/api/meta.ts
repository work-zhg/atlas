"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { http } from "@/lib/http";
import { qk } from "./keys";
import type { ModelInfo, ToolInfo } from "./types";

/**
 * 编辑器里的模型从哪来（经模型管理平台时才有，agent-platform/doc/design/model-design.html 7.2）。
 *
 *   none            新建的智能体（还没保存）：列出平台上登记的全部模型
 *   pending_models  它的客户端 Key 还没分配模型：同上，分配之前不能运行
 *   active          列出 Key 的可用模型
 *   blocked         Key 被停用；no_models 分配的模型都不可用了
 */
export interface ModelKeyInfo {
  status: "none" | "pending_models" | "active" | "blocked" | "no_models";
  notes: string[];
}

interface ModelListResponse {
  data: ModelInfo[];
  gateway_reachable: boolean;
  key?: ModelKeyInfo | null;
}

/**
 * 模型目录 —— 编辑器据此决定渲染 effort 分段器还是 temperature 滑块（§3 D3）。
 * 每个模型收不收哪些参数由目录给出，前端不要自己硬编码模型名判断。
 * 经模型管理平台时按这个智能体的客户端 Key 列出（与权限类型无关）。
 */
export function useModels(ctx: { agentId?: string } = {}) {
  return useQuery({
    queryKey: [...qk.models, ctx.agentId ?? ""],
    queryFn: () =>
      http.get<ModelListResponse>("/v1/models", ctx.agentId ? { agent_id: ctx.agentId } : undefined),
    // 管理员分配模型后要能看到：和工具列表一样缓 1 分钟
    staleTime: 60_000,
  });
}

/** 编辑器里 MCP 工具按这个智能体的 MCP Key 列出（经 MCP 网关时才有） */
export interface McpSubjectInfo {
  /** 恒为 agent：MCP 按智能体的 Key 判权，与智能体的权限类型无关 */
  kind: "user" | "agent";
  /** Key 在用户中心的主体；新建、还没保存（还没有 Key）时为空 */
  uid: string | null;
  /** active | blocked | none（还没有） */
  key_status: string;
  /** 已启用、但这把 Key 用不了的服务个数（不列出它们） */
  hidden_servers: number;
  notes: string[];
}

export interface ToolListResponse {
  data: ToolInfo[];
  mcp_subject?: McpSubjectInfo | null;
}

/**
 * 工具目录。MCP 工具按这个 Agent 的权限主体列出：编辑已有的给 agentId，新建的给 authSubject
 * （以人为权限 = 按你自己的权限；以 Agent 为权限 = 按它的数字员工，没保存过就还没有）。
 */
export function useTools(ctx: { agentId?: string; authSubject?: "user" | "agent" } = {}) {
  return useQuery({
    queryKey: [...qk.tools, ctx.agentId ?? "", ctx.agentId ? "" : (ctx.authSubject ?? "")],
    queryFn: () =>
      http.get<ToolListResponse>(
        "/v1/tools",
        ctx.agentId ? { agent_id: ctx.agentId } : { auth_subject: ctx.authSubject },
      ),
    staleTime: 60_000,
  });
}

/** 编辑器里可选的知识集按谁的权限列出（同 MCP：运行时知识库按同一个主体判） */
export interface KnowledgeSubjectInfo {
  /** user = 以人为权限（当前用户）；agent = 以 Agent 为权限（它的数字员工） */
  kind: "user" | "agent";
  /** 以 Agent 为权限、还没有数字员工（没保存过）时为空 */
  uid: string | null;
  notes: string[];
}

/** 一个可选的知识集：名称、介绍由维护人在知识库里写；datasets 只列权限主体能读的库 */
export interface KnowledgeSetInfo {
  id: string;
  name: string;
  description: string;
  top_k: number;
  datasets: { id: string; name: string; description?: string | null; document_count: number }[];
}

export interface KnowledgeListResponse {
  data: KnowledgeSetInfo[];
  subject: KnowledgeSubjectInfo;
}

/**
 * 可选的知识集：权限主体能用的（其中至少有一个库能读）。编辑已有的给 agentId，新建的给 authSubject（同 useTools）。
 * ★ 选了不是授权：以 Agent 为权限时要先把库共享给它的数字员工。
 */
export function useKnowledgeSets(ctx: { agentId?: string; authSubject?: "user" | "agent" } = {}) {
  return useQuery({
    queryKey: [...qk.knowledgeSets, ctx.agentId ?? "", ctx.agentId ? "" : (ctx.authSubject ?? "")],
    queryFn: () =>
      http.get<KnowledgeListResponse>(
        "/v1/knowledge-sets",
        ctx.agentId ? { agent_id: ctx.agentId } : { auth_subject: ctx.authSubject },
      ),
    staleTime: 60_000,
  });
}

/** 保存智能体时服务端会核对的上限（有的是运营能改的系统参数）：编辑器照它提前提示 */
export interface SpecLimits {
  skill_index_budget_chars: number;
  max_knowledge_sets: number;
  max_suggested_questions: number;
  suggested_question_chars: number;
}

export function useSpecLimits() {
  return useQuery({
    queryKey: ["spec-limits"],
    queryFn: () => http.get<SpecLimits>("/v1/spec-limits"),
    staleTime: 60_000,
  });
}

export interface CatalogPreviewSet {
  id: string;
  name: string;
  description: string;
  /** 里面能读的库的名称 */
  datasets: string[];
}

/** 这些知识集在智能体的提示词里是什么样：服务端用对话时的同一段代码生成 */
export function useCatalogPreview(sets: CatalogPreviewSet[], kind: "native" | "cli" = "native", enabled = true) {
  return useQuery({
    queryKey: ["knowledge-catalog-preview", kind, sets],
    queryFn: () => http.post<{ text: string; lines: string[] }>("/v1/knowledge-sets/catalog-preview", { kind, sets }),
    enabled: enabled && sets.length > 0,
    staleTime: 60_000,
    // 边打字边预览：新的没回来之前先显示上一份
    placeholderData: keepPreviousData,
  });
}

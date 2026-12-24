"use client";

import type { CatalogPreviewSet } from "@atlas/api-types/agent";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { http } from "@/lib/http";
import { qk } from "./keys";

/**
 * 编辑器里的模型从哪来：none = 新建、还没保存，列出平台上登记的全部模型；pending_models = 它的 Key
 * 还没分配模型，同上，分配之前不能运行；active = 列出 Key 能用的；blocked = Key 被停用；
 * no_models = 分配的模型都不能用了。
 */
export type { ModelKeyOut as ModelKeyInfo } from "@atlas/api-types/agent";

/**
 * 模型目录 —— 编辑器据此决定渲染 effort 分段器还是 temperature 滑块（§3 D3）。
 * 每个模型收不收哪些参数由目录给出，前端不要自己硬编码模型名判断。
 * 经模型管理平台时按这个智能体的客户端 Key 列出（与权限类型无关）。
 */
export function useModels(ctx: { agentId?: string } = {}) {
  return useQuery({
    queryKey: [...qk.models, ctx.agentId ?? ""],
    queryFn: () =>
      http.get("/v1/models", ctx.agentId ? { agent_id: ctx.agentId } : undefined),
    // 管理员分配模型后要能看到：和工具列表一样缓 1 分钟
    staleTime: 60_000,
  });
}

/** 编辑器里 MCP 工具按这个智能体的 MCP Key 列出：kind 恒为 agent，和智能体的权限类型无关 */
export type { McpSubjectOut as McpSubjectInfo, ToolListResponse } from "@atlas/api-types/agent";

/**
 * 工具目录。MCP 工具按这个 Agent 的权限主体列出：编辑已有的给 agentId，新建的给 authSubject
 * （以人为权限 = 按你自己的权限；以 Agent 为权限 = 按它的数字员工，没保存过就还没有）。
 */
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

/** 编辑器里可选的知识集按谁的权限列出（以人为权限 = 当前用户；以 Agent 为权限 = 它的数字员工） */
export type {
  CatalogPreviewSet,
  KnowledgeListResponse,
  KnowledgeSetInfo,
  KnowledgeSubjectOut as KnowledgeSubjectInfo,
  SpecLimitsOut as SpecLimits,
} from "@atlas/api-types/agent";

/**
 * 可选的知识集：权限主体能用的（其中至少有一个库能读）。编辑已有的给 agentId，新建的给 authSubject（同 useTools）。
 * ★ 选了不是授权：以 Agent 为权限时要先把库共享给它的数字员工。
 */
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

/** 保存智能体时服务端会核对的上限（有的是运营能改的系统参数）：编辑器照它提前提示 */
export function useSpecLimits() {
  return useQuery({
    queryKey: ["spec-limits"],
    queryFn: () => http.get("/v1/spec-limits"),
    staleTime: 60_000,
  });
}

/** 这些知识集在智能体的提示词里是什么样：服务端用对话时的同一段代码生成 */
export function useCatalogPreview(sets: CatalogPreviewSet[], kind: "native" | "cli" = "native", enabled = true) {
  return useQuery({
    queryKey: ["knowledge-catalog-preview", kind, sets],
    queryFn: () => http.post("/v1/knowledge-sets/catalog-preview", { kind, sets }),
    enabled: enabled && sets.length > 0,
    staleTime: 60_000,
    // 边打字边预览：新的没回来之前先显示上一份
    placeholderData: keepPreviousData,
  });
}

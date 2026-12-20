"use client";

/** 对话框模型选择器的候选：这个智能体能用的模型（按它的 Key 列出，与编辑器同一个接口）。 */
import { useQuery } from "@tanstack/react-query";

import { useAtlasHttp } from "../client";
import { qk } from "./keys";
import type { components } from "./schema";

type ModelListResponse = components["schemas"]["ModelListResponse"];
type ModelInfo = components["schemas"]["ModelInfo"];

export function useAgentModels(agentId: string | undefined, enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    // ★ 与 Atlas 编辑器的 useModels 同一个 key、同一个接口：两边共用缓存
    queryKey: [...qk.models, agentId ?? ""],
    queryFn: () => http.get<ModelListResponse>("/v1/models", { agent_id: agentId }),
    enabled: Boolean(agentId) && enabled,
    // 管理员给智能体分配模型后要能看到：和编辑器一样缓 1 分钟
    staleTime: 60_000,
  });
}

/**
 * 选择器里列的：Key 可用时它的模型。此刻没有线路能用的（is_available=false）也列，选择器里置灰。
 * Key 待分配、停用时接口列的是平台上的全部模型，但这个智能体一个也用不了 —— 不给选。
 */
export function selectableModels(res: ModelListResponse | undefined) {
  if (!res || (res.key && res.key.status !== "active")) return [];
  return res.data.filter((m) => m.selectable);
}

/**
 * 这一轮实际用哪个模型。picked：用户在选择器里选的；preferred：会话记住的或智能体配置的。
 * 没选、而 preferred 此刻用不了时换成第一个能用的（replaced 给出被换掉的，选择器据此提示）。
 * preferred 不在列表里（列表还没取到、Key 没分配它）时不猜，照原样。
 */
export function resolveModel(picked: string | null, preferred: string, models: ModelInfo[]) {
  if (picked) return { model: picked, replaced: undefined };
  const current = models.find((m) => m.model === preferred);
  const fallback = models.find((m) => m.is_available);
  if (current && !current.is_available && fallback) return { model: fallback.model, replaced: current };
  return { model: preferred, replaced: undefined };
}

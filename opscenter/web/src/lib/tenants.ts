"use client";

/** 租户目录的查询：服务端分页，按 id 取名字，进行中的操作。都以 ["tenants"] 开头，改了一起失效。 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { PAGE_SIZE } from "@atlas/ui";

import { api } from "./api";
import type { TenantState } from "./types";

const ROOT = ["tenants"] as const;

interface Query {
  q?: string;
  state?: TenantState;
  page?: number;
  limit?: number;
}

const pageOf = ({ q, state = "all", page = 1, limit = PAGE_SIZE }: Query) =>
  api.get("/tenants", { q, state, limit, offset: (page - 1) * limit });

export function useTenants(query: Query, opts: { refetchInterval?: number; enabled?: boolean } = {}) {
  return useQuery({
    queryKey: [...ROOT, "page", query],
    queryFn: () => pageOf(query),
    placeholderData: keepPreviousData,
    ...opts,
  });
}

/** 有进行中操作的租户（左侧列表） */
export function useTenantsInProgress() {
  return useQuery({
    queryKey: [...ROOT, "in-progress"],
    queryFn: () => api.get("/tenants/in-progress"),
    refetchInterval: 10_000,
  });
}

/** 一页里的几个租户（最多 200 个）：各系统只给租户 id，按它取名称和企业代码 */
export function useTenantsById(ids: string[]) {
  const wanted = [...new Set(ids)].sort();
  return useQuery({
    queryKey: [...ROOT, "by-id", wanted],
    queryFn: async () => {
      const { data } = await api.get("/tenants", { ids: wanted, limit: 200 });
      return new Map(data.map((t) => [t.id, t]));
    },
    enabled: wanted.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

/** 全部正常的企业的 id：一页 200 个地翻完 */
export async function allActiveTenantIds(): Promise<string[]> {
  const ids: string[] = [];
  for (let page = 1; ; page++) {
    const { data, total } = await pageOf({ state: "active", page, limit: 200 });
    ids.push(...data.map((t) => t.id));
    if (!data.length || ids.length >= total) return ids;
  }
}

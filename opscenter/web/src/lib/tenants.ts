"use client";

/** 租户目录的查询：服务端分页，按 id 取名字，进行中的操作。都以 ["tenants"] 开头，改了一起失效。 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { PAGE_SIZE } from "@atlas/ui";

import { api } from "./api";
import type { Tenant, TenantPage, TenantState } from "./types";

const ROOT = ["tenants"] as const;

interface Query {
  q?: string;
  state?: TenantState;
  page?: number;
  limit?: number;
}

function path({ q, state = "all", page = 1, limit = PAGE_SIZE }: Query): string {
  const p = new URLSearchParams({ state, limit: String(limit), offset: String((page - 1) * limit) });
  if (q) p.set("q", q);
  return `/tenants?${p}`;
}

export function useTenants(query: Query, opts: { refetchInterval?: number; enabled?: boolean } = {}) {
  return useQuery({
    queryKey: [...ROOT, "page", query],
    queryFn: () => api.get<TenantPage>(path(query)),
    placeholderData: keepPreviousData,
    ...opts,
  });
}

/** 有进行中操作的租户（左侧列表） */
export function useTenantsInProgress() {
  return useQuery({
    queryKey: [...ROOT, "in-progress"],
    queryFn: () => api.get<Tenant[]>("/tenants/in-progress"),
    refetchInterval: 10_000,
  });
}

/** 一页里的几个租户（最多 200 个）：各系统只给租户 id，按它取名称和企业代码 */
export function useTenantsById(ids: string[]) {
  const wanted = [...new Set(ids)].sort();
  return useQuery({
    queryKey: [...ROOT, "by-id", wanted],
    queryFn: async () => {
      const p = new URLSearchParams({ limit: "200" });
      wanted.forEach((id) => p.append("ids", id));
      const { data } = await api.get<TenantPage>(`/tenants?${p}`);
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
    const { data, total } = await api.get<TenantPage>(path({ state: "active", page, limit: 200 }));
    ids.push(...data.map((t) => t.id));
    if (!data.length || ids.length >= total) return ids;
  }
}

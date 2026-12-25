"use client";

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

export function useTenantsInProgress() {
  return useQuery({
    queryKey: [...ROOT, "in-progress"],
    queryFn: () => api.get("/tenants/in-progress"),
    refetchInterval: 10_000,
  });
}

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

export async function allActiveTenantIds(): Promise<string[]> {
  const ids: string[] = [];
  for (let page = 1; ; page++) {
    const { data, total } = await pageOf({ state: "active", page, limit: 200 });
    ids.push(...data.map((t) => t.id));
    if (!data.length || ids.length >= total) return ids;
  }
}

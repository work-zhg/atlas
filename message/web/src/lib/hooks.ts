import type { RecordOut } from "@atlas/api-types/message";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "./api";

export type RecordRef = { direction: "in" | "out"; id: string };

export interface RecordFilter {
  direction?: "in" | "out";
  status?: RecordOut["status"];
  system?: string;
  channel?: string;
  bot?: string;
  q?: string;
}

export interface BotFilter {
  q?: string;
  system?: string;
  channel?: string;
  kind?: "app" | "group";
}

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

export function useMyAccounts(waiting: boolean) {
  return useQuery({
    queryKey: ["accounts"],
    queryFn: () => api.get("/me/accounts"),
    refetchInterval: waiting ? 3_000 : false,
  });
}

export function useOptions() {
  return useQuery({ queryKey: ["options"], queryFn: () => api.get("/options"), staleTime: Infinity });
}

export function useStatuses() {
  return useQuery({ queryKey: ["record-statuses"], queryFn: () => api.get("/records/statuses"), staleTime: Infinity });
}

export function useBots(page: number, size: number, filter: BotFilter = {}) {
  return useQuery({
    queryKey: ["bots", page, size, filter],
    queryFn: () => api.get("/bots", { page, size, ...filter }),
    placeholderData: keepPreviousData,
  });
}

export function useBot(id: string) {
  return useQuery({ queryKey: ["bots", id], queryFn: () => api.get(`/bots/${id}`), enabled: !!id, refetchInterval: 15_000 });
}

export function useRecords(filter: RecordFilter, size: number) {
  return useInfiniteQuery({
    queryKey: ["records", filter, size],
    queryFn: ({ pageParam }) => api.get("/records", { ...filter, size, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next ?? undefined,
  });
}

export function useRecord(at: RecordRef | null) {
  return useQuery({
    queryKey: ["record", at?.direction, at?.id],
    queryFn: () => api.get(`/records/${at!.direction}/${at!.id}`),
    enabled: at !== null,
    refetchInterval: (q) => (q.state.data && ["sending", "handling"].includes(q.state.data.status) ? 2_000 : false),
  });
}

export function useMatches(bot: string | undefined, show: "all" | "matched" | "unmatched", q: string, page: number, size: number) {
  return useQuery({
    queryKey: ["matches", bot, show, q, page, size],
    queryFn: () => api.get(`/bots/${bot!}/matches`, { show, q, page, size }),
    enabled: !!bot,
    placeholderData: keepPreviousData,
  });
}

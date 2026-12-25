import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "./api";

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

export function useBots(page: number, size: number, enabled: boolean) {
  return useQuery({
    queryKey: ["bots", page, size],
    queryFn: () => api.get("/bots", { page, size }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

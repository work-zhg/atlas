import type { MetricOut, paths, ViewColumnOut, ViewOut, ViewRowsOut } from "@atlas/api-types/monitoring";
import { typedHttp, webClient } from "@atlas/web-core";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

export type DataView = ViewOut;
export type ViewColumn = ViewColumnOut;
export type Metric = MetricOut;
export type Cell = ViewRowsOut["data"][number][number];

const http = (endpoint: string) => typedHttp<paths, "/v1">(webClient(endpoint));

export function useViews(endpoint: string) {
  return useQuery({ queryKey: ["views", endpoint], queryFn: () => http(endpoint).get("/views") });
}

export function useView(endpoint: string, name: string) {
  return useQuery({ queryKey: ["views", endpoint, name], queryFn: () => http(endpoint).get(`/views/${name}`) });
}

export function useViewRows(endpoint: string, name: string, ask: { day: string; company: string } | null) {
  return useQuery({
    queryKey: ["views", endpoint, name, "rows", ask],
    queryFn: () => http(endpoint).get(`/views/${name}/rows`, ask ?? {}),
    enabled: ask !== null,
    placeholderData: keepPreviousData,
  });
}

export function useCompanies(endpoint: string, name: string, enabled: boolean) {
  return useQuery({ queryKey: ["views", endpoint, name, "companies"], queryFn: () => http(endpoint).get(`/views/${name}/companies`), enabled });
}

export function useMetrics(endpoint: string, q: string) {
  return useQuery({
    queryKey: ["metrics", endpoint, q],
    queryFn: () => http(endpoint).get("/metrics", { q }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

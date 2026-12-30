import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "./api";
import { asDashboard, type DashboardView, type Visibility } from "./types";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

const CHANGED_ELSEWHERE = { refetchOnWindowFocus: true } as const;

export interface DashboardQuery {
  view?: DashboardView;
  group?: string;
  q?: string;
  editable?: boolean;
  sort?: "group" | "updated";
  page?: number;
  size?: number;
}

export function useDashboards(query: DashboardQuery = {}, enabled = true) {
  return useQuery({
    queryKey: ["dashboards", "page", query],
    queryFn: () => api.get("/dashboards", { ...query }),
    placeholderData: keepPreviousData,
    enabled,
    ...CHANGED_ELSEWHERE,
  });
}

export function useDashboardSummary() {
  return useQuery({ queryKey: ["dashboards", "summary"], queryFn: () => api.get("/dashboards/summary"), ...CHANGED_ELSEWHERE });
}

const FEED_SIZE = 50;

export function useDashboardFeed(q: string) {
  return useInfiniteQuery({
    queryKey: ["dashboards", "feed", q],
    initialPageParam: 1,
    queryFn: ({ pageParam }) => api.get("/dashboards", { q, page: pageParam, size: FEED_SIZE }),
    getNextPageParam: (last, pages) => (pages.length * FEED_SIZE < last.total ? pages.length + 1 : undefined),
    placeholderData: keepPreviousData,
    ...CHANGED_ELSEWHERE,
  });
}

export function useDashboard(id: string | undefined) {
  return useQuery({
    queryKey: ["dashboard", id],
    queryFn: async () => asDashboard(await api.get(`/dashboards/${id}`)),
    enabled: !!id,
    ...CHANGED_ELSEWHERE,
  });
}

export function useDashboardToEdit(id: string | undefined) {
  const query = useQuery({
    queryKey: ["dashboard", id],
    queryFn: async () => asDashboard(await api.get(`/dashboards/${id}`)),
    enabled: !!id,
    ...CHANGED_ELSEWHERE,
    refetchOnMount: "always",
  });
  return { board: query.isFetchedAfterMount ? query.data : undefined, error: query.error };
}

export interface DatasetQuery {
  conn?: string;
  visibility?: Visibility;
  readable?: "yes";
  q?: string;
  sort?: "name" | "updated";
  page?: number;
  size?: number;
}

export function useDatasets(query: DatasetQuery = {}, enabled = true) {
  return useQuery({
    queryKey: ["datasets", "page", query],
    queryFn: () => api.get("/datasets", { ...query }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useDatasetSummary() {
  return useQuery({ queryKey: ["datasets", "summary"], queryFn: () => api.get("/datasets/summary") });
}

export function useDataset(id: string | undefined) {
  return useQuery({
    queryKey: ["dataset", id],
    queryFn: () => api.get(`/datasets/${id}`),
    enabled: !!id,
  });
}

export function useUsage(id: string | undefined, page = 1) {
  return useQuery({
    queryKey: ["dataset-usage", id, page],
    queryFn: () => api.get(`/datasets/${id}/usage`, { page }),
    placeholderData: keepPreviousData,
    enabled: !!id,
  });
}

export function useConnections(enabled = true) {
  return useQuery({
    queryKey: ["connections"],
    queryFn: () => api.get("/connections"),
    enabled,
  });
}

export function useConnectionKinds() {
  return useQuery({
    queryKey: ["connection-kinds"],
    queryFn: () => api.get("/connection-kinds"),
    staleTime: Infinity,
  });
}

export function useTables(conn: string | undefined) {
  return useQuery({
    queryKey: ["tables", conn],
    queryFn: () => api.get(`/connections/${conn}/tables`),
    enabled: !!conn,
    retry: false,
  });
}

export function useTimePresets() {
  return useQuery({
    queryKey: ["time-presets"],
    queryFn: () => api.get("/time-presets"),
    staleTime: Infinity,
  });
}

import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "./api";
import { type MetricRow, sentMetric } from "./dataset";
import { asDashboard, type DashboardView, type DatasetColumn, type Measured, type Origin, type SourceIn, type Visibility } from "./types";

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
  origin?: Origin;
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

export const datasetQuery = (id: string | undefined) => ({
  queryKey: ["dataset", id],
  queryFn: () => api.get(`/datasets/${id}`),
});

export function useDataset(id: string | undefined) {
  return useQuery({ ...datasetQuery(id), enabled: !!id });
}

export function useDatasetToEdit(id: string) {
  const query = useQuery({ ...datasetQuery(id), refetchOnMount: "always" });
  return { data: query.isFetchedAfterMount ? query.data : undefined, error: query.error };
}

export function useDatasetRows(id: string, version: number) {
  return useQuery({ queryKey: ["dataset", id, "rows", version], queryFn: () => api.get(`/datasets/${id}/rows`) });
}

export interface MeasureAsk extends SourceIn {
  columns: Pick<DatasetColumn, "name" | "type">[];
  metrics: MetricRow[];
}

export const measure = async ({ metrics, ...source }: MeasureAsk): Promise<Map<string, Measured>> => {
  const found = metrics.length ? await api.post("/datasets/measure", { ...source, metrics: metrics.map(sentMetric) }) : [];
  return new Map(found.map((one, i) => [metrics[i]!.key, one]));
};

export function useMeasured(ask: MeasureAsk | null) {
  return useQuery({
    queryKey: ["measured", ask],
    queryFn: () => measure(ask!),
    enabled: !!ask?.metrics.length,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: 60_000,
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

export const columnsQuery = (conn: string | undefined, table: string | undefined) => ({
  queryKey: ["columns", conn, table],
  queryFn: () => api.get(`/connections/${conn}/tables/${encodeURIComponent(table ?? "")}`),
});

export function useColumns(conn: string | undefined, table: string | undefined) {
  return useQuery({ ...columnsQuery(conn, table), enabled: !!conn && !!table });
}

export function useTimePresets() {
  return useQuery({
    queryKey: ["time-presets"],
    queryFn: () => api.get("/time-presets"),
    staleTime: Infinity,
  });
}

/** 接口的读取（react-query）。写操作就在各页面里用 api.* 再 invalidate。 */
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "./api";
import { asDashboard, type DashboardView, type Visibility } from "./types";

/** 当前的人。401 = 没登录；403 APP_FORBIDDEN = 没开通报表平台 */
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

export interface DashboardQuery {
  view?: DashboardView;
  group?: string;
  q?: string;
  /** 只要我能改的 */
  editable?: boolean;
  sort?: "group" | "updated";
  page?: number;
  size?: number;
}

/** 看板列表的一页：筛选、翻页都在服务端 */
export function useDashboards(query: DashboardQuery = {}, enabled = true) {
  return useQuery({
    queryKey: ["dashboards", "page", query],
    queryFn: () => api.get("/dashboards", { ...query }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** 各分类、各分组有几个看板 */
export function useDashboardSummary() {
  return useQuery({ queryKey: ["dashboards", "summary"], queryFn: () => api.get("/dashboards/summary") });
}

const FEED_SIZE = 50;

/** 左侧栏用的看板列表：按分组排，往下「显示更多」 */
export function useDashboardFeed(q: string) {
  return useInfiniteQuery({
    queryKey: ["dashboards", "feed", q],
    initialPageParam: 1,
    queryFn: ({ pageParam }) => api.get("/dashboards", { q, page: pageParam, size: FEED_SIZE }),
    getNextPageParam: (last, pages) => (pages.length * FEED_SIZE < last.total ? pages.length + 1 : undefined),
    placeholderData: keepPreviousData,
  });
}

export function useDashboard(id: string | undefined) {
  return useQuery({
    queryKey: ["dashboard", id],
    queryFn: async () => asDashboard(await api.get(`/dashboards/${id}`)),
    enabled: !!id,
  });
}

export interface DatasetQuery {
  conn?: string;
  visibility?: Visibility;
  /** yes = 只要我能看数据的 */
  readable?: "yes";
  q?: string;
  sort?: "name" | "updated";
  page?: number;
  size?: number;
}

/** 数据集列表的一页：筛选、翻页都在服务端 */
export function useDatasets(query: DatasetQuery = {}, enabled = true) {
  return useQuery({
    queryKey: ["datasets", "page", query],
    queryFn: () => api.get("/datasets", { ...query }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** 一共几个数据集、分布在哪些分析库 */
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

/** 接口的读取（react-query）。写操作就在各页面里用 api.* 再 invalidate。 */
import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type {
  Connection,
  ConnectionKind,
  Dashboard,
  DashboardBrief,
  Dataset,
  DatasetBrief,
  Me,
  TableInfo,
  TimePresets,
  Usage,
} from "./types";

/** 当前的人。401 = 没登录；403 APP_FORBIDDEN = 没开通报表平台 */
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/me"), retry: false, staleTime: 30_000 });
}

export function useDashboards() {
  return useQuery({ queryKey: ["dashboards"], queryFn: () => api.get<DashboardBrief[]>("/dashboards") });
}

export function useDashboard(id: string | undefined) {
  return useQuery({
    queryKey: ["dashboard", id],
    queryFn: () => api.get<Dashboard>(`/dashboards/${id}`),
    enabled: !!id,
  });
}

export function useDatasets() {
  return useQuery({ queryKey: ["datasets"], queryFn: () => api.get<DatasetBrief[]>("/datasets") });
}

export function useDataset(id: string | undefined) {
  return useQuery({
    queryKey: ["dataset", id],
    queryFn: () => api.get<Dataset>(`/datasets/${id}`),
    enabled: !!id,
  });
}

export function useUsage(id: string | undefined) {
  return useQuery({
    queryKey: ["dataset-usage", id],
    queryFn: () => api.get<Usage[]>(`/datasets/${id}/usage`),
    enabled: !!id,
  });
}

export function useConnections(enabled = true) {
  return useQuery({
    queryKey: ["connections"],
    queryFn: () => api.get<Connection[]>("/connections"),
    enabled,
  });
}

export function useConnectionKinds() {
  return useQuery({
    queryKey: ["connection-kinds"],
    queryFn: () => api.get<ConnectionKind[]>("/connection-kinds"),
    staleTime: Infinity,
  });
}

export function useTables(conn: string | undefined) {
  return useQuery({
    queryKey: ["tables", conn],
    queryFn: () => api.get<TableInfo[]>(`/connections/${conn}/tables`),
    enabled: !!conn,
    retry: false,
  });
}

export function useTimePresets() {
  return useQuery({
    queryKey: ["time-presets"],
    queryFn: () => api.get<TimePresets>("/time-presets"),
    staleTime: Infinity,
  });
}

import type { Level } from "@atlas/api-types/logquery";
import { useSystems, withCapability } from "@atlas/ops-ui";
import { PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import dayjs from "dayjs";

import { logOps } from "./api";

export type { Level, LogLineOut as LogLine, QueryRecordOut as QueryRecord, VolumeSlot } from "@atlas/api-types/logquery";

type Api = ReturnType<typeof logOps>;

function useLogQuery<T>(key: unknown[], fetch: (api: Api) => Promise<T>, enabled = true, staleTime = 0) {
  const { data: systems } = useSystems();
  const system = withCapability(systems, "log_query")[0];
  return useQuery({
    queryKey: ["logs", ...key],
    queryFn: () => fetch(logOps(system!.code)),
    enabled: !!system && enabled,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime,
  });
}

export interface Filter {
  q: string;
  service: string;
  level: Level | "";
  last: number;
  from: string;
  to: string;
}

export const DEFAULT_LAST = 60;

const REQUEST_ID = /^[0-9a-f]{32}$|^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
export const isRequestId = (q: string) => REQUEST_ID.test(q.trim());

export function toQuery(f: Filter, now: number) {
  const fixed = !!f.from && !!f.to;
  const end = fixed ? f.to : dayjs(now).toISOString();
  const start = fixed ? f.from : dayjs(now).subtract(f.last, "minute").toISOString();
  const q = f.q.trim();
  return { start, end, service: f.service, level: f.level || undefined, ...(isRequestId(q) ? { request_id: q } : { text: q }) };
}
type Query = ReturnType<typeof toQuery>;

export const useLogs = (query: Query | null) => useLogQuery(["search", query], (api) => api.get("/logs/search", query!), !!query, Infinity);
export const useVolume = (query: Query | null) => useLogQuery(["volume", query], (api) => api.get("/logs/volume", query!), !!query, Infinity);
export const useServices = () => useLogQuery(["services"], (api) => api.get("/logs/services"), true, 300_000);
export const useRecords = (page: number) => useLogQuery(["records", page], (api) => api.get("/logs/records", { limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }));

export const LEVEL: Record<Level, { label: string; color: string; tag: string }> = {
  error: { label: "错误", color: "var(--danger)", tag: "error" },
  warning: { label: "警告", color: "var(--warning)", tag: "warning" },
  info: { label: "信息", color: "var(--line-2)", tag: "default" },
};

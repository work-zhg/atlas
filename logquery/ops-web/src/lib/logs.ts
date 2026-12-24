/**
 * 日志查询的接口（经运营中心转发，atlas_logquery/api/logs.py）。都是只读的；每查一次后端记一笔。
 */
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
    // 每查一次都记一笔：没查成也不自动重试，由人点「重试」
    retry: false,
    staleTime,
  });
}

/** 查的条件，都写在地址里：能收藏、能发给别人，监控告警也能直接链过来 */
export interface Filter {
  /** 请求编号，或者要找的文字 */
  q: string;
  service: string;
  level: Level | "";
  /** 最近多久（分钟）；from、to 都有时不看它 */
  last: number;
  from: string;
  to: string;
}

export const DEFAULT_LAST = 60;

/** 请求编号是 32 位十六进制，也有带短横的 uuid。别的都当文字找 */
const REQUEST_ID = /^[0-9a-f]{32}$|^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
export const isRequestId = (q: string) => REQUEST_ID.test(q.trim());

/** 一次查询：条件，和按下「查询」的时刻（「最近一小时」从那一刻往前算，翻看时不会变） */
export function toQuery(f: Filter, now: number) {
  const fixed = !!f.from && !!f.to;
  const end = fixed ? f.to : dayjs(now).toISOString();
  const start = fixed ? f.from : dayjs(now).subtract(f.last, "minute").toISOString();
  const q = f.q.trim();
  return { start, end, service: f.service, level: f.level || undefined, ...(isRequestId(q) ? { request_id: q } : { text: q }) };
}
type Query = ReturnType<typeof toQuery>;

/** 查过的不会变，也不再记一笔 */
export const useLogs = (query: Query | null) => useLogQuery(["search", query], (api) => api.get("/logs/search", query!), !!query, Infinity);
export const useVolume = (query: Query | null) => useLogQuery(["volume", query], (api) => api.get("/logs/volume", query!), !!query, Infinity);
export const useServices = () => useLogQuery(["services"], (api) => api.get("/logs/services"), true, 300_000);
export const useRecords = (page: number) => useLogQuery(["records", page], (api) => api.get("/logs/records", { limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }));

export const LEVEL: Record<Level, { label: string; color: string; tag: string }> = {
  error: { label: "错误", color: "var(--danger)", tag: "error" },
  warning: { label: "警告", color: "var(--warning)", tag: "warning" },
  info: { label: "信息", color: "var(--line-2)", tag: "default" },
};

import type { Level } from "@atlas/api-types/logquery";
import { PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import dayjs from "dayjs";

import { t } from "@/i18n";
import { logquery } from "./api";

export type { Level, LogLineOut as LogLine, QueryRecordOut as QueryRecord, VolumeSlot } from "@atlas/api-types/logquery";

function useLogQuery<T>(key: unknown[], queryFn: () => Promise<T>, staleTime = 0) {
  return useQuery({ queryKey: ["logs", ...key], queryFn, placeholderData: keepPreviousData, retry: false, staleTime });
}

export interface Filter {
  q: string;
  service: string;
  level: Level | "";
  last: number;
  from: string;
  to: string;
}

export const DEFAULT_LAST = 15;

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

export const useLogs = (query: Query) => useLogQuery(["search", query], () => logquery.get("/logs/search", query), Infinity);
export const useVolume = (query: Query) => useLogQuery(["volume", query], () => logquery.get("/logs/volume", query), Infinity);
export const useServices = () => useLogQuery(["services"], () => logquery.get("/logs/services"), 300_000);
export const useRecords = (page: number) => useLogQuery(["records", page], () => logquery.get("/logs/records", { limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }));

export const LEVEL: Record<Level, { label: string; color: string; tag: string }> = {
  error: { label: t("level.error"), color: "var(--danger)", tag: "error" },
  warning: { label: t("level.warning"), color: "var(--warning)", tag: "warning" },
  info: { label: t("level.info"), color: "var(--line-2)", tag: "default" },
};

export const levelOf = (level: string) => LEVEL[level as Level] ?? { label: level, color: "var(--line-2)", tag: "default" };

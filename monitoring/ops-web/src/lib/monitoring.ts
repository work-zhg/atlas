import type { ChannelOut as Channel, ConfigsOut, MessageStatus } from "@atlas/api-types/monitoring";
import { errorText, PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

import { monitoring } from "./api";

export type {
  AlertConfigOut as AlertConfig,
  AlertOut as Alert,
  BaseRuleOut as BaseRule,
  ChannelOut as Channel,
  ConfigRow,
  Definition,
  Level,
  MessageOut as Message,
  MessageStatus,
  PreviewOut as Preview,
  ProblemOut as Problem,
  VersionOut as Version,
} from "@atlas/api-types/monitoring";

const KEY = "monitoring";
const LIVE_MS = 15_000;
const APPLYING_MS = 3_000;

function useMonitoringQuery<T>(key: unknown[], queryFn: () => Promise<T>, every?: (data: T | undefined) => number | false, enabled = true) {
  return useQuery({
    queryKey: [KEY, ...key],
    queryFn,
    enabled,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => every?.(q.state.data) ?? false,
  });
}

const at = (page: number) => ({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });
const applying = (d: ConfigsOut | undefined) => (d?.data.some((c) => c.release?.status === "applying") ? APPLYING_MS : LIVE_MS);

export const useAlerts = (enabled: boolean) => useMonitoringQuery(["alerts"], () => monitoring.get("/monitoring/alerts"), () => LIVE_MS, enabled);
export const useHistory = (search: string, days: number, page: number, enabled: boolean) =>
  useMonitoringQuery(["history", search, days, page], () => monitoring.get("/monitoring/alerts/history", { search, days, ...at(page) }), undefined, enabled);
export const useMessages = (search: string, status: MessageStatus[], page: number) =>
  useMonitoringQuery(["messages", search, status, page], () => monitoring.get("/monitoring/messages", { search, status, ...at(page) }));
export const useConfigs = (search: string, page: number, enabled = true) =>
  useMonitoringQuery(["configs", search, page], () => monitoring.get("/monitoring/configs", { search, ...at(page) }), applying, enabled);
export const useConfig = (id: string | null) => useMonitoringQuery(["config", id], () => monitoring.get(`/monitoring/configs/${id!}`), undefined, !!id);
export const useVersions = (id: string, page: number) =>
  useMonitoringQuery(["versions", id, page], () => monitoring.get(`/monitoring/configs/${id}/versions`, at(page)));
export const useBaseRules = (enabled: boolean) => useMonitoringQuery(["base-rules"], () => monitoring.get("/monitoring/base-rules"), undefined, enabled);
export const useUsage = (search: string, failing: boolean, page: number) =>
  useMonitoringQuery(["usage", search, failing, page], () => monitoring.get("/monitoring/business/usage", { search, failing, ...at(page) }), () => LIVE_MS);
export const useChannels = () => useMonitoringQuery(["channels"], () => monitoring.get("/monitoring/channels"));
export const useBots = (kind: Channel["kind"], q: string) =>
  useMonitoringQuery(["bots", kind, q], () => monitoring.get("/monitoring/channels/bots", { kind, q }), undefined, kind !== "mail");
export const usePeople = (q: string) => useMonitoringQuery(["people", q], () => monitoring.get("/monitoring/people", { q }));

export function useRefresh() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: [KEY] });
}

export function useAct() {
  const refresh = useRefresh();
  const { message } = App.useApp();
  return async (work: () => Promise<unknown>, done?: string): Promise<boolean> => {
    try {
      await work();
      if (done) message.success(done);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    } finally {
      void refresh();
    }
  };
}

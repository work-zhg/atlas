/**
 * 监控告警的接口（经运营中心转发，atlas_monitoring/api/）。
 *
 * 三级：只读能看；读写能静默、重发通知（值班）；Owner 能改配置、试运行、改渠道（一段 SQL 查得到所有企业的数）。
 */
import type { ConfigsOut, MessageStatus } from "@atlas/api-types/monitoring";
import { useAccess, useSystems, withCapability } from "@atlas/ops-ui";
import { errorText, PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

import { monitoringOps } from "./api";

export type {
  AlertConfigOut as AlertConfig,
  AlertGroupOut as AlertGroup,
  AlertObject,
  BaseRuleOut as BaseRule,
  ChannelOut as Channel,
  ConfigRow,
  Definition,
  Level,
  MessageOut as Message,
  MessageStatus,
  PastAlert,
  PreviewOut as Preview,
  ProblemOut as Problem,
  VersionOut as Version,
} from "@atlas/api-types/monitoring";

type Api = ReturnType<typeof monitoringOps>;

const KEY = "monitoring";
/** 正在触发的隔多久看一次；有发布在等 Prometheus 换规则时看得勤一点 */
const LIVE_MS = 15_000;
const APPLYING_MS = 3_000;

export const ADMIN_TIP = "一段 SQL 查得到所有企业的数，所以改配置、试运行、改渠道都要这个模块的 Owner 权限";

export function useMonitoring() {
  const { data: systems } = useSystems();
  const acc = useAccess();
  const system = withCapability(systems, "alerting")[0];
  return {
    api: system ? monitoringOps(system.code) : undefined,
    writable: !!system && acc.write(system.module),
    owner: !!system && acc.owner(system.module),
  };
}

function useMonitoringQuery<T>(key: unknown[], fetch: (api: Api) => Promise<T>, every?: (data: T | undefined) => number | false, enabled = true) {
  const { api } = useMonitoring();
  return useQuery({
    queryKey: [KEY, ...key],
    queryFn: () => fetch(api!),
    enabled: !!api && enabled,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => every?.(q.state.data) ?? false,
  });
}

const at = (page: number) => ({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });
const applying = (d: ConfigsOut | undefined) => (d?.data.some((c) => c.release?.status === "applying") ? APPLYING_MS : LIVE_MS);

export const useAlerts = () => useMonitoringQuery(["alerts"], (api) => api.get("/monitoring/alerts"), () => LIVE_MS);
export const useHistory = (search: string, days: number, page: number) =>
  useMonitoringQuery(["history", search, days, page], (api) => api.get("/monitoring/alerts/history", { search, days, ...at(page) }));
export const useMessages = (search: string, status: MessageStatus[], page: number) =>
  useMonitoringQuery(["messages", search, status, page], (api) => api.get("/monitoring/messages", { search, status, ...at(page) }));
export const useConfigs = (search: string, page: number) =>
  useMonitoringQuery(["configs", search, page], (api) => api.get("/monitoring/configs", { search, ...at(page) }), applying);
export const useConfig = (id: string | null) => useMonitoringQuery(["config", id], (api) => api.get(`/monitoring/configs/${id!}`), undefined, !!id);
export const useVersions = (id: string, page: number) =>
  useMonitoringQuery(["versions", id, page], (api) => api.get(`/monitoring/configs/${id}/versions`, at(page)));
export const useBaseRules = () => useMonitoringQuery(["base-rules"], (api) => api.get("/monitoring/base-rules"));
export const useChannels = () => useMonitoringQuery(["channels"], (api) => api.get("/monitoring/channels"));

/** 做一件事：成了刷新、提示，没成说原因。返回成没成。 */
export function useAct() {
  const { api } = useMonitoring();
  const qc = useQueryClient();
  const { message } = App.useApp();
  return async (work: (api: Api) => Promise<unknown>, done?: string): Promise<boolean> => {
    try {
      await work(api!);
      if (done) message.success(done);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    } finally {
      void qc.invalidateQueries({ queryKey: [KEY] });
    }
  };
}

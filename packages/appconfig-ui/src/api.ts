/**
 * 应用配置的管理接口 —— 与 infra-platform/libs/appconfig/src/atlas_appconfig/routes.py 一一对应：
 *
 *   GET   {endpoint}                    本版本代码声明的 key：类型、默认值、是否已覆盖、生效值、版本
 *   GET   {endpoint}/{key}
 *   PUT   {endpoint}/{key}              改值（value=null 恢复默认值），带期望版本；不对 409
 *   GET   {endpoint}/{key}/revisions    历史，最新的在前
 *   POST  {endpoint}/{key}/rollback     把某一版的值写成新版本，带期望版本
 *
 * endpoint = 宿主挂 ConfigRoutes 的位置（如 Atlas 是 `${API_BASE}/v1/configs`）。
 * ★ 类型手写、跟着 routes.py 的 ConfigOut / RevisionOut / SetIn / RollbackIn 改：库不属于任何一个宿主，
 *   没有一份可以生成类型的 openapi.json。
 */
import { ApiError, makeHttp, webClient } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";

import type { ConfigValue } from "./value";

export interface ConfigOut {
  key: string;
  /** ValueType.describe()：int、string、list<string>、map<int>…… 用 parseType 解析 */
  type: string;
  description: string;
  default: ConfigValue;
  /** 库里覆盖的值；null = 用默认值 */
  value: ConfigValue | null;
  effective: ConfigValue;
  overridden: boolean;
  /** 进程启动时就用掉的参数：改了要重启才生效（老版本的服务没有这个字段） */
  restart?: boolean;
  version: number;
  updated_by: string;
  updated_at: string;
}

export interface RevisionOut {
  version: number;
  /** 这一版覆盖的值；null = 这一版用默认值（登记、恢复默认） */
  value: ConfigValue | null;
  note: string;
  changed_by: string;
  created_at: string;
}

export interface SetIn {
  value: ConfigValue | null;
  expected_version: number;
  note?: string;
}

export interface RollbackIn {
  to_version: number;
  expected_version: number;
}

/** atlas_appconfig.model.SYSTEM：登记时记的操作人 */
export const SYSTEM = "system";

export interface AppConfigApi {
  endpoint: string;
  list: () => Promise<ConfigOut[]>;
  get: (key: string) => Promise<ConfigOut>;
  set: (key: string, body: SetIn) => Promise<ConfigOut>;
  revisions: (key: string) => Promise<RevisionOut[]>;
  rollback: (key: string, body: RollbackIn) => Promise<ConfigOut>;
}

export function appConfigApi(endpoint: string): AppConfigApi {
  const http = makeHttp(webClient(endpoint));
  const at = (key: string) => `/${encodeURIComponent(key)}`;
  return {
    endpoint,
    list: () => http.get(""),
    get: (key) => http.get(at(key)),
    set: (key, body) => http.put(at(key), body),
    revisions: (key) => http.get(`${at(key)}/revisions`),
    rollback: (key, body) => http.post(`${at(key)}/rollback`, body),
  };
}

/** 别人先改了（期望版本对不上） */
export const isConflict = (error: unknown): boolean => error instanceof ApiError && error.status === 409;

/** 查询键带上 endpoint：同一页面嵌两个应用的配置也不会串缓存。 */
export const qk = {
  all: (endpoint: string) => ["atlas-appconfig", endpoint] as const,
  list: (endpoint: string) => ["atlas-appconfig", endpoint, "list"] as const,
  revisions: (endpoint: string, key: string) => ["atlas-appconfig", endpoint, "revisions", key] as const,
};

export function useConfigs(api: AppConfigApi) {
  // 配置的意义就是「改完立即生效」：每次进页面都重新取，不用宿主默认的缓存时长
  return useQuery({ queryKey: qk.list(api.endpoint), queryFn: api.list, staleTime: 0 });
}

export function useRevisions(api: AppConfigApi, key: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.revisions(api.endpoint, key),
    queryFn: () => api.revisions(key),
    enabled,
    staleTime: 0,
  });
}

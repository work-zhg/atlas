import type * as gen from "@atlas/api-types/usercenter";
import { ApiError, typedHttp, webClient } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";

import type { ConfigValue } from "./value";

type Described = Omit<gen.ConfigOut, "default" | "value" | "effective" | "secret"> & { default: ConfigValue };

export type PlainConfig = Described & { secret: false; value: ConfigValue | null; effective: ConfigValue };

export type SecretConfig = Described & { secret: true; value: null; effective: null };

export type ConfigOut = PlainConfig | SecretConfig;

export type RevisionOut = Omit<gen.ConfigRevisionOut, "value"> & { value: ConfigValue | null };

export type SetIn = Omit<gen.SetIn, "value"> & { value: ConfigValue | null };

export const SYSTEM = "system";

export interface AppConfigApi {
  endpoint: string;
  list: () => Promise<ConfigOut[]>;
  get: (key: string) => Promise<PlainConfig>;
  set: (key: string, body: SetIn) => Promise<PlainConfig>;
  revisions: (key: string) => Promise<RevisionOut[]>;
  rollback: (key: string, body: gen.RollbackIn) => Promise<PlainConfig>;
}

export function appConfigApi(endpoint: string): AppConfigApi {
  const http = typedHttp<gen.paths, "/ops/v1/configs">(webClient(endpoint));
  const at = encodeURIComponent;
  return {
    endpoint,
    list: () => http.get("") as Promise<ConfigOut[]>,
    get: (key) => http.get(`/${at(key)}`) as Promise<PlainConfig>,
    set: (key, body) => http.put(`/${at(key)}`, body) as Promise<PlainConfig>,
    revisions: (key) => http.get(`/${at(key)}/revisions`) as Promise<RevisionOut[]>,
    rollback: (key, body) => http.post(`/${at(key)}/rollback`, body) as Promise<PlainConfig>,
  };
}

export const isConflict = (error: unknown): boolean => error instanceof ApiError && error.status === 409;

export const qk = {
  all: (endpoint: string) => ["atlas-appconfig", endpoint] as const,
  list: (endpoint: string) => ["atlas-appconfig", endpoint, "list"] as const,
  revisions: (endpoint: string, key: string) => ["atlas-appconfig", endpoint, "revisions", key] as const,
};

export function useConfigs(api: AppConfigApi) {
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

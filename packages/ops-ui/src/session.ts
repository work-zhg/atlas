import { atLeast } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";

import type { Capability } from "@atlas/api-types/opscenter";

import { api } from "./api";
import type { Level, Me, SystemInfo } from "./types";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

export function useSystems(enabled = true) {
  return useQuery({ queryKey: ["systems"], queryFn: () => api.get("/systems"), staleTime: 300_000, enabled });
}

export function withCapability(systems: SystemInfo[] | undefined, cap: Capability): SystemInfo[] {
  return (systems ?? []).filter((s) => s.capabilities.includes(cap));
}

export function systemName(systems: SystemInfo[] | undefined, code: string): string {
  return systems?.find((s) => s.code === code)?.name ?? code;
}

export const TENANT_MODULE = "OpsTenant";

export interface Access {
  level: (module: string) => Level;
  read: (module: string) => boolean;
  write: (module: string) => boolean;
  owner: (module: string) => boolean;
  has: (module: string, need: Level) => boolean;
  moduleOf: (system: string) => string;
  canAudit: boolean;
}

export function access(me: Me | undefined, systems: SystemInfo[] | undefined): Access {
  const levels = new Map((me?.modules ?? []).map((m) => [m.code, m.level]));
  const level = (module: string): Level => levels.get(module) ?? "NONE";
  const at = (module: string, need: Level) => atLeast(level(module), need);
  const bySystem = new Map((me?.modules ?? []).filter((m) => m.system).map((m) => [m.system!, m.code]));
  return {
    level,
    read: (m) => at(m, "READ"),
    write: (m) => at(m, "WRITE"),
    owner: (m) => at(m, "OWNER"),
    has: at,
    moduleOf: (system) => bySystem.get(system) ?? systems?.find((s) => s.code === system)?.module ?? "",
    canAudit: !!me?.can_audit,
  };
}

export function useAccess(): Access {
  const { data: me } = useMe();
  const { data: systems } = useSystems();
  return access(me, systems);
}

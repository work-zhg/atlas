import { usePathParams } from "@atlas/site";
import { atLeast, type Level } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { CapabilityKey, Instance } from "./types";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

export function useInstances() {
  return useQuery({ queryKey: ["instances"], queryFn: () => api.get("/instances"), staleTime: 30_000 });
}

export function useCurrentInstance() {
  const { instance: id } = usePathParams("/i/[instance]");
  const { data, isLoading, isLoadingError, error, refetch } = useInstances();
  const instance: Instance | undefined = data?.find((i) => i.instance_uuid === id);
  return { id, instance, loading: isLoading, error: isLoadingError ? error : null, retry: () => void refetch() };
}

export const LEVEL_TEXT: Record<Level, string> = { NONE: "无", READ: "只读", WRITE: "读写", OWNER: "Owner" };

export function guard(level: Level | undefined, need: Level) {
  if (atLeast(level, need)) return { disabled: false, title: undefined };
  return {
    disabled: true,
    title: `要这个实例的「${LEVEL_TEXT[need]}」权限：你现在是${LEVEL_TEXT[level ?? "NONE"]}`,
  };
}

export function can(instance: Instance | undefined, cap: CapabilityKey): boolean {
  return !!instance?.capabilities.find((c) => c.key === cap)?.supported;
}

export function cannotReason(instance: Instance | undefined, cap: CapabilityKey): string | undefined {
  const c = instance?.capabilities.find((x) => x.key === cap);
  return c && !c.supported ? (c.reason ?? undefined) : undefined;
}

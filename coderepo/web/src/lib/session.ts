import { atLeast, type Level } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { api } from "./api";
import type { CapabilityKey, Instance } from "./types";

/** 当前的人（网关写的身份 + 用户中心里的授权）。401 = 没登录；403 APP_FORBIDDEN = 没开通代码仓库。 */
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

/** 全部实例和我对各自的级别（顶栏实例切换器）。 */
export function useInstances() {
  return useQuery({ queryKey: ["instances"], queryFn: () => api.get("/instances"), staleTime: 30_000 });
}

/** 路由里的当前实例：/i/{实例}/… */
export function useCurrentInstance() {
  const params = useParams<{ instance?: string }>();
  const id = params?.instance;
  const { data, isLoading, isLoadingError, error, refetch } = useInstances();
  const instance: Instance | undefined = data?.find((i) => i.instance_uuid === id);
  // error：实例列表没取到，不能当成「没有这个实例」
  return { id, instance, loading: isLoading, error: isLoadingError ? error : null, retry: () => void refetch() };
}

export const LEVEL_TEXT: Record<Level, string> = { NONE: "无", READ: "只读", WRITE: "读写", OWNER: "Owner" };

/** 级别不够：按钮照样显示但置灰，悬停说明要什么（不直接藏掉，免得以为没有这个功能）。 */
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

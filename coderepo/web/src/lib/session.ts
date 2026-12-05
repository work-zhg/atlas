import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { api } from "./api";
import type { CapabilityKey, Instance, Level, Me } from "./types";

/** 当前的人（网关写的身份 + 用户中心里的授权）。401 = 没登录；403 APP_FORBIDDEN = 没开通代码仓库。 */
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/me"), retry: false, staleTime: 30_000 });
}

/** 全部实例和我对各自的级别（顶栏实例切换器）。 */
export function useInstances() {
  return useQuery({ queryKey: ["instances"], queryFn: () => api.get<Instance[]>("/instances"), staleTime: 30_000 });
}

/** 路由里的当前实例：/i/{实例}/… */
export function useCurrentInstance(): { id: string | undefined; instance: Instance | undefined; loading: boolean } {
  const params = useParams<{ instance?: string }>();
  const id = params?.instance;
  const { data, isLoading } = useInstances();
  return { id, instance: data?.find((i) => i.instance_uuid === id), loading: isLoading };
}

export const RANK: Record<Level, number> = { NONE: 0, READ: 1, WRITE: 2, OWNER: 3 };
export const LEVEL_TEXT: Record<Level, string> = { NONE: "无", READ: "只读", WRITE: "读写", OWNER: "Owner" };

export function atLeast(level: Level | undefined, need: Level): boolean {
  return RANK[level ?? "NONE"] >= RANK[need];
}

/** 级别不够：按钮照样显示但置灰，悬停说明要什么（不直接藏掉，免得以为没有这个功能）。 */
export function guard(level: Level | undefined, need: Level) {
  if (atLeast(level, need)) return { disabled: false as const };
  return {
    disabled: true as const,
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

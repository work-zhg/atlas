import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { Level, Me } from "./types";

/** 当前管理员（网关写的身份 + 用户中心里的授权）。401 = 没登录；403 NOT_KMS_ADMIN = 没开通。 */
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/me"), retry: false, staleTime: 30_000 });
}

export const RANK: Record<Level, number> = { NONE: 0, READ: 1, WRITE: 2, OWNER: 3 };
export const LEVEL_TEXT: Record<Level, string> = { NONE: "无", READ: "只读", WRITE: "读写", OWNER: "Owner" };

/**
 * 「密钥」的级别（c4-model/kms/design-kms.html 原理 6）：单把密钥的和「全部密钥」的取高的。
 * 只管显隐和置灰，接口会再判一次。
 */
export function levelOf(me: Me | undefined, keyId?: string): Level {
  if (!me) return "NONE";
  const own = keyId ? (me.key_levels[keyId] ?? "NONE") : "NONE";
  return RANK[own] > RANK[me.key_all] ? own : me.key_all;
}

export function atLeast(level: Level, need: Level): boolean {
  return RANK[level] >= RANK[need];
}

/** 级别不够：按钮照样显示但置灰，悬停说明要什么级别（不直接藏掉，免得以为没有这个功能） */
export function guard(level: Level, need: Level, scope = "") {
  if (atLeast(level, need)) return { disabled: false as const };
  return {
    disabled: true as const,
    title: `要${scope}「密钥」${LEVEL_TEXT[need]}：你现在是${LEVEL_TEXT[level]}`,
  };
}

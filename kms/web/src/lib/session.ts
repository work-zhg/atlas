import { atLeast, higher } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { Level, Me } from "./types";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

export const LEVEL_TEXT: Record<Level, string> = { NONE: "无", READ: "只读", WRITE: "读写", OWNER: "Owner" };

export function levelOf(me: Me | undefined, keyId?: string): Level {
  if (!me) return "NONE";
  const own = keyId ? (me.key_levels[keyId] ?? "NONE") : "NONE";
  return higher(own, me.key_all);
}

export function guard(level: Level, need: Level, scope = "") {
  if (atLeast(level, need)) return { disabled: false, title: undefined };
  return {
    disabled: true,
    title: `要${scope}「密钥」${LEVEL_TEXT[need]}：你现在是${LEVEL_TEXT[level]}`,
  };
}

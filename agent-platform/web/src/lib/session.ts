import type { MeOut } from "@atlas/api-types/agent";
import { useQuery } from "@tanstack/react-query";

import { http } from "@/lib/http";

export type Me = MeOut;

export const ME_KEY = ["me"] as const;

export function useMe() {
  return useQuery({ queryKey: ME_KEY, queryFn: () => http.get("/v1/me"), staleTime: 60_000 });
}

export function can(me: Me | undefined, ...ops: string[]): boolean {
  return !!me && ops.some((op) => me.operations.includes(op));
}

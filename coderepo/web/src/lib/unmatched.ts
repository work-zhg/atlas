import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { RemoteUser } from "./types";

/**
 * 实例上还没有对应的账号，现从代码平台一页页取。
 * ★ next_cursor 是「从实例的第几页接着取」：大多数账号都有对应时，一次可能只多出几个，甚至一个都没有。
 */
export function useUnmatched(iid: string | undefined, q: string, enabled: boolean) {
  const query = useInfiniteQuery({
    queryKey: ["unmatched", iid, q],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam }) =>
      api.get<{ items: RemoteUser[]; next_cursor: number | null }>(`/instances/${iid}/unmatched`, {
        q: q || undefined,
        cursor: pageParam,
      }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: !!iid && enabled,
    placeholderData: keepPreviousData,
  });
  return { query, users: query.data?.pages.flatMap((p) => p.items) ?? [] };
}

import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";

import { api } from "./api";

export function useUnmatched(iid: string | undefined, q: string, enabled: boolean) {
  const query = useInfiniteQuery({
    queryKey: ["unmatched", iid, q],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam }) =>
      api.get(`/instances/${iid}/unmatched`, {
        q: q || undefined,
        cursor: pageParam,
      }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: !!iid && enabled,
    placeholderData: keepPreviousData,
  });
  return { query, users: query.data?.pages.flatMap((p) => p.items) ?? [] };
}

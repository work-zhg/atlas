"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { useAtlasHttp } from "../client";
import { qk } from "./keys";
import type { Message, Page } from "./types";

export function useThread(threadId: string | undefined) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.threads.detail(threadId ?? ""),
    queryFn: () => http.get(`/v1/threads/${threadId}`),
    enabled: Boolean(threadId),
  });
}

export function useMessages(threadId: string | undefined) {
  const http = useAtlasHttp();
  return useInfiniteQuery({
    queryKey: qk.threads.messages(threadId ?? ""),
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      http.get(`/v1/threads/${threadId}/messages`, {
        cursor: pageParam,
        limit: 50,
      }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: Boolean(threadId),
  });
}

export function flattenMessages(pages: Page<Message>[] | undefined): Message[] {
  if (!pages) return [];
  return pages.flatMap((p) => p.data).reverse();
}

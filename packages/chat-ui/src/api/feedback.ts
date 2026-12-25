"use client";

import type { FeedbackOut } from "@atlas/api-types/agent";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAtlasHttp } from "../client";
import type { FeedbackReason } from "../lib/labels";
import { qk } from "./keys";

export type Feedback = FeedbackOut;
export type Rating = Feedback["rating"];

export function useThreadFeedback(threadId: string, enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.threads.feedback(threadId),
    queryFn: () => http.get(`/v1/threads/${threadId}/feedback`),
    select: (res) => Object.fromEntries(res.data.map((f) => [f.message_id, f])) as Record<string, Feedback>,
    enabled: Boolean(threadId) && enabled,
    staleTime: 60_000,
  });
}

export interface SetFeedbackInput {
  messageId: string;
  rating: Rating | null;
  reasons?: FeedbackReason[];
  comment?: string;
}

export function useSetFeedback(threadId: string) {
  const http = useAtlasHttp();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ messageId, rating, reasons = [], comment = "" }: SetFeedbackInput): Promise<void> => {
      const url = `/v1/threads/${threadId}/messages/${messageId}/feedback` as const;
      if (rating === null) await http.del(url);
      else await http.put(url, { rating, reasons, comment });
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.threads.feedback(threadId) }),
  });
}

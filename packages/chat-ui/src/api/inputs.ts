"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAtlasHttp } from "../client";
import { qk } from "./keys";
import type { PendingInput } from "./types";

export function useInputs(threadId: string, enabled: boolean) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.threads.inputs(threadId),
    queryFn: () => http.get(`/v1/threads/${threadId}/inputs`),
    select: (list) => list.data,
    enabled,
  });
}

export interface ChangeInput {
  id: string;
  content: PendingInput["content"];
}

export function useChangeInput(threadId: string) {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: ({ id, content }: ChangeInput) => http.patch(`/v1/threads/${threadId}/inputs/${id}`, { content }),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.threads.inputs(threadId) }),
  });
}

export function useWithdrawInput(threadId: string) {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: (id: string) => http.del(`/v1/threads/${threadId}/inputs/${id}`),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.threads.inputs(threadId) }),
  });
}

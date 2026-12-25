"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";

export function useThreadContext(threadId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["thread-context", threadId],
    queryFn: () =>
      http.get(`/v1/threads/${threadId}/context`),
    enabled: Boolean(threadId) && enabled,
    staleTime: 10_000,
  });
}

export function useCompactThread(threadId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (focus: string) =>
      http.post(`/v1/threads/${threadId}/compact`, { focus }),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["thread-context", threadId] }),
  });
}

const INSTRUCTION = { me: "/v1/instructions/me", tenant: "/v1/instructions/tenant" } as const;

export function useInstruction(scope: "me" | "tenant") {
  return useQuery({
    queryKey: ["instruction", scope],
    queryFn: () => http.get(INSTRUCTION[scope]),
    retry: 1,
  });
}

export function useSaveInstruction(scope: "me" | "tenant") {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (content: string) =>
      http.put(INSTRUCTION[scope], { content }),
    onSuccess: (data) => qc.setQueryData(["instruction", scope], data),
  });
}

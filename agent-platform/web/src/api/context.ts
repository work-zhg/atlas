"use client";

/**
 * 上下文管理（doc/context-management-design.html §10 / §16）：
 * 会话的上下文用量与构成、手动压缩；持久指令（个人 / 租户）。
 */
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

/** 一处的内容取不到时页面还要接着用：两个地址分开写 */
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

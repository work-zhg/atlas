"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { http } from "@/lib/http";

export function useAgentBots(agentId: string) {
  return useQuery({
    queryKey: ["agent-bots", agentId],
    queryFn: () => http.get(`/v1/agents/${agentId}/bots`),
  });
}

export function useBotCandidates(agentId: string, channel: string, q: string) {
  return useQuery({
    queryKey: ["agent-bots", agentId, "candidates", channel, q],
    queryFn: () => http.get(`/v1/agents/${agentId}/bots/${channel}/candidates`, { q }),
    placeholderData: keepPreviousData,
  });
}

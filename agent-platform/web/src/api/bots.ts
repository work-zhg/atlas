"use client";

import { useQuery } from "@tanstack/react-query";

import { http } from "@/lib/http";

export function useAgentBots(agentId: string) {
  return useQuery({
    queryKey: ["agent-bots", agentId],
    queryFn: () => http.get(`/v1/agents/${agentId}/bots`),
  });
}

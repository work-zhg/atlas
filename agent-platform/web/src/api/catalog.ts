"use client";

import { useQuery } from "@tanstack/react-query";

import { http } from "@/lib/http";
import { qk } from "./keys";

export function useSkillCatalog() {
  return useQuery({
    queryKey: qk.catalog.skills,
    queryFn: () => http.get("/v1/skills"),
    staleTime: 30_000,
  });
}

export function useMcpServers() {
  return useQuery({
    queryKey: qk.catalog.mcp,
    queryFn: () => http.get("/v1/mcp/servers"),
    staleTime: 30_000,
  });
}

export function useMcpServer(name: string | undefined) {
  return useQuery({
    queryKey: qk.catalog.mcpServer(name ?? ""),
    queryFn: () => http.get(`/v1/mcp/servers/${name}`),
    enabled: !!name,
  });
}

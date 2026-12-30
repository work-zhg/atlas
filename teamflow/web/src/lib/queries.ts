"use client";

import { PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "./api";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), staleTime: 60_000 });
}

export function useTeams(q = "") {
  return useQuery({
    queryKey: ["teams", q],
    queryFn: () => api.get("/teams", { q, limit: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
}

export function useTeam(id: string | undefined) {
  return useQuery({ queryKey: ["teams", "one", id], queryFn: () => api.get(`/teams/${id}`), enabled: !!id });
}

export function useTeamMembers(id: string | undefined) {
  return useQuery({
    queryKey: ["team", id, "members"],
    queryFn: () => api.get(`/teams/${id}/members`),
    enabled: !!id,
  });
}

export function useTeamAgents(id: string | undefined) {
  return useQuery({
    queryKey: ["team", id, "agents"],
    queryFn: () => api.get(`/teams/${id}/agents`),
    enabled: !!id,
  });
}

export function useAgentCards(team: string | undefined) {
  return useQuery({
    queryKey: ["team", team, "agents", "cards"],
    queryFn: () => api.get(`/teams/${team}/agents/cards`),
    enabled: !!team,
    staleTime: 60_000,
  });
}

export function useAgentCandidates(team: string | undefined, q: string, enabled: boolean) {
  return useQuery({
    queryKey: ["team", team, "candidates", q],
    queryFn: () => api.get(`/teams/${team}/agents/candidates`, { q }),
    enabled: !!team && enabled,
  });
}

export function useDepts() {
  return useQuery({ queryKey: ["depts"], queryFn: () => api.get("/depts"), staleTime: 60_000 });
}

export function useTeamChannels(id: string | undefined) {
  return useQuery({
    queryKey: ["team", id, "channels"],
    queryFn: () => api.get(`/teams/${id}/channels`),
    enabled: !!id,
  });
}

export function useTemplates(team: string | undefined) {
  return useQuery({
    queryKey: ["team", team, "templates"],
    queryFn: () => api.get(`/teams/${team}/templates`),
    enabled: !!team,
  });
}

export function useTemplate(id: string | undefined, { fresh = false } = {}) {
  return useQuery({
    queryKey: ["template", id],
    queryFn: () => api.get(`/templates/${id}`),
    enabled: !!id,
    refetchOnWindowFocus: fresh ? "always" : false,
  });
}

export function useProjects(team: string | undefined) {
  return useQuery({
    queryKey: ["team", team, "projects"],
    queryFn: () => api.get(`/teams/${team}/projects`),
    enabled: !!team,
  });
}

export function useProject(id: string | undefined) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => api.get(`/projects/${id}`),
    enabled: !!id,
  });
}

export interface ProcessFilter {
  status?: string;
  template_id?: string;
  mine?: boolean;
  q?: string;
}

export function useProcesses(project: string | undefined, filter: ProcessFilter, page: number) {
  return useQuery({
    queryKey: ["project", project, "processes", filter, page],
    queryFn: () =>
      api.get(`/projects/${project}/processes`, {
        ...filter,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      }),
    enabled: !!project,
    placeholderData: keepPreviousData,
  });
}

export function useProcess(id: string | undefined) {
  return useQuery({
    queryKey: ["process", id],
    queryFn: () => api.get(`/processes/${id}`),
    enabled: !!id,
  });
}

export function useNode(process: string | undefined, node: string | undefined) {
  return useQuery({
    queryKey: ["node", process, node],
    queryFn: () => api.get(`/processes/${process}/nodes/${node}`),
    enabled: !!process && !!node,
  });
}

export function useEvents(process: string | undefined) {
  return useQuery({
    queryKey: ["process", process, "events"],
    queryFn: () => api.get(`/processes/${process}/events`),
    enabled: !!process,
  });
}

const WORKING_SPACE_MS = 10_000;

export function useSpace(process: string | undefined, dir = "", working = false) {
  return useQuery({
    queryKey: ["process", process, "space", dir],
    queryFn: () => api.get(`/processes/${process}/space`, { dir }),
    enabled: !!process,
    refetchInterval: working ? WORKING_SPACE_MS : false,
  });
}

export function useMarket(category: string, enabled = true) {
  return useQuery({
    queryKey: ["market", "list", category],
    queryFn: () =>
      api.get("/market", {
        category: category === "all" ? undefined : category,
      }),
    enabled,
  });
}

export function useMarketTemplate(id: string | undefined) {
  return useQuery({
    queryKey: ["market", id],
    queryFn: () => api.get(`/market/${id}`),
    enabled: !!id,
  });
}

export function useTodos() {
  return useQuery({ queryKey: ["todos"], queryFn: () => api.get("/todos"), refetchInterval: 20_000 });
}

export function useNotifications() {
  return useInfiniteQuery({
    queryKey: ["notifications"],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      api.get("/notifications", { cursor: pageParam }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: 30_000,
  });
}

export function useNames(ids: (string | null | undefined)[]) {
  const uniq = [...new Set(ids.filter((x): x is string => !!x))].sort();
  return useQuery({
    queryKey: ["names", uniq.join(",")],
    queryFn: () => api.get("/people/names", { ids: uniq.join(",") }),
    enabled: uniq.length > 0,
    staleTime: 5 * 60_000,
  });
}

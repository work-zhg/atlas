import type { NewcomerOut, RepoIn } from "@atlas/api-types/wiki";
import { ApiError } from "@atlas/web-core";
import { keepPreviousData, useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { t } from "@/i18n";
import { api } from "./api";
import type { Preview } from "./types";

export type RepoRef = RepoIn;
export type Scope = "all" | "mine" | "archived";

const POLL_MS = 1500;
const SYNC_POLL_MS = 3000;
const FILE_KEEP_MS = 60_000;

export const PROJECTS_PER_PAGE = 24;

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

export function useCounts() {
  return useQuery({ queryKey: ["projects", "counts"], queryFn: () => api.get("/projects/counts") });
}

export function useProjects(scope: Scope, q: string, page: number, size = PROJECTS_PER_PAGE) {
  return useQuery({
    queryKey: ["projects", "list", scope, q, page, size],
    queryFn: () => api.get("/projects", { scope, q, offset: (page - 1) * size, limit: size }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.items.some((p) => p.status === "creating" && !p.error) ? POLL_MS : false),
  });
}

export function useProject(id: string) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => api.get(`/projects/${id}`),
    enabled: !!id,
    refetchInterval: (query) => (query.state.data?.status === "creating" && !query.state.data.error ? POLL_MS : false),
  });
}

export function useTree(id: string, enabled: boolean) {
  return useQuery({ queryKey: ["tree", id], queryFn: () => api.get(`/projects/${id}/tree`), enabled });
}

export function usePreview(id: string, path: string, version: string | undefined, commit: string | null) {
  return useQuery({
    queryKey: ["preview", id, path, version],
    queryFn: () => api.get(`/projects/${id}/preview`, { path, commit }),
    enabled: !!version,
    staleTime: Infinity,
    placeholderData: (last: Preview | undefined) => (last?.path === path ? last : undefined),
    refetchInterval: (query) => (query.state.data?.state === "running" ? POLL_MS : false),
  });
}

export function usePdf(id: string, preview: Preview) {
  const from = preview.kind === "pdf" ? "raw" : "converted";
  return useQuery({
    queryKey: ["pdf", id, preview.blob_id, from],
    queryFn: async () => {
      const { blob } = await api.file(`/projects/${id}/${from}`, { query: { path: preview.path, commit: preview.commit } });
      return blob;
    },
    staleTime: Infinity,
    gcTime: FILE_KEEP_MS,
  });
}

export function useSource(id: string, path: string, commit: string | null) {
  return useQuery({
    queryKey: ["source", id, path, commit],
    queryFn: () => api.get(`/projects/${id}/text`, { path, commit, limit: 100_000 }),
    staleTime: Infinity,
  });
}

export function useHistory(id: string, path: string | null, enabled = true) {
  return useInfiniteQuery({
    queryKey: ["history", id, path],
    queryFn: ({ pageParam }) => api.get(`/projects/${id}/history`, { path, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next ?? undefined,
    enabled,
  });
}

export function useDiff(id: string, commit: string) {
  return useQuery({
    queryKey: ["diff", id, commit],
    queryFn: () => api.get(`/projects/${id}/commits/${commit}/diff`),
    enabled: commit !== "",
    staleTime: Infinity,
  });
}

export function useStanding(id: string, commit: string) {
  return useQuery({ queryKey: ["standing", id, commit], queryFn: () => api.get(`/projects/${id}/commits/${commit}/standing`) });
}

export function useSearch(q: string, project?: string, limit = 20) {
  return useInfiniteQuery({
    queryKey: ["search", q, project, limit],
    queryFn: ({ pageParam }) => api.get("/search", { q, project_id: project, offset: pageParam, limit }),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const got = pages.reduce((sum, p) => sum + p.items.length, 0);
      return last.items.length > 0 && got < last.total ? got : undefined;
    },
    enabled: q !== "",
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.pages.at(-1)?.indexing ? SYNC_POLL_MS : false),
  });
}

export function useMembers(id: string) {
  return useQuery({
    queryKey: ["members", id],
    queryFn: () => api.get(`/projects/${id}/members`),
    refetchInterval: (query) => (query.state.data?.issues.some((i) => !i.error) ? SYNC_POLL_MS : false),
  });
}

export function usePeople(q: string) {
  return useQuery({
    queryKey: ["directory", "users", q],
    queryFn: () => api.get("/directory/users", { q }),
    enabled: q !== "",
    placeholderData: keepPreviousData,
  });
}

export function useDepts() {
  return useQuery({ queryKey: ["directory", "depts"], queryFn: () => api.get("/directory/depts"), staleTime: 60_000 });
}

export function useClone(id: string) {
  return useQuery({ queryKey: ["clone", id], queryFn: () => api.get(`/projects/${id}/clone`), staleTime: 60_000 });
}

export function useRefresh(id: string) {
  const qc = useQueryClient();
  return useCallback(
    () =>
      Promise.all(
        [["tree", id], ["history", id], ["standing", id], ["project", id], ["search"], ["projects"]].map((queryKey) => qc.invalidateQueries({ queryKey })),
      ),
    [qc, id],
  );
}

export function useRepoChoices(q: string) {
  return useInfiniteQuery({
    queryKey: ["repo-choices", q],
    queryFn: ({ pageParam }) => api.get("/repo-choices", { q, page: pageParam }),
    initialPageParam: 1,
    getNextPageParam: (last, pages) => (last.has_more ? pages.length + 1 : undefined),
    placeholderData: keepPreviousData,
  });
}

export function useRepoPreview(repo: RepoRef | null) {
  return useQuery({
    queryKey: ["repo-preview", repo],
    queryFn: () => api.get(`/repo-choices/${repo?.instance_id}/${repo?.remote_id}`),
    enabled: !!repo,
    retry: false,
  });
}

export function useGitMembers(id: string) {
  return useQuery({ queryKey: ["members", id, "git"], queryFn: () => api.get(`/projects/${id}/members/git`), retry: false });
}

export const isMissing = (error: unknown) => error instanceof ApiError && error.status === 404;

export const LEVELS: Record<NewcomerOut["level"], string> = { NONE: t("common.noPermission"), READ: t("common.readOnly"), WRITE: t("common.readWrite"), OWNER: "Owner" };

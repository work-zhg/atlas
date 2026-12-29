"use client";

import type { MemorySource, RevisionOut } from "@atlas/api-types/agent";
import { PAGE_SIZE } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { t } from "@/i18n";
import { http } from "@/lib/http";
import { qk } from "./keys";

const ROOT = ["memories"] as const;

export const memoryKeys = {
  all: ROOT,
  topics: [...ROOT, "topics"] as const,
  topic: (code: string) => [...ROOT, "topic", code] as const,
  entries: (q: EntryQuery) => [...ROOT, "entries", q] as const,
  entry: (number: number) => [...ROOT, "entry", number] as const,
  revisions: (page: number) => [...ROOT, "revisions", page] as const,
  settings: [...ROOT, "settings"] as const,
  backfills: (unseen: boolean) => [...ROOT, "backfills", unseen] as const,
};

export const SOURCE_LABEL: Record<MemorySource, string> = {
  user: t("memorySource.user"),
  agent: t("memorySource.agent"),
  backfill: t("memorySource.backfill"),
};

export function sourceLabel(source: MemorySource | null): string {
  return source ? SOURCE_LABEL[source] : t("memorySource.unknown");
}

export const REVISION_KIND_LABEL: Record<RevisionOut["kind"], string> = {
  write: t("memoryOp.write"),
  undo: t("common.undo"),
  restore: t("memoryOp.restore"),
  move: t("memoryOp.move"),
  split: t("memoryOp.split"),
};

function retry(n: number, err: Error): boolean {
  return !(err instanceof ApiError && err.status === 503) && n < 2;
}

export function isMemoryDisabled(err: unknown): boolean {
  return err instanceof ApiError && err.code === "MEMORY_NOT_ENABLED";
}

export function useMemoryTopics() {
  return useQuery({
    queryKey: memoryKeys.topics,
    queryFn: () => http.get("/v1/memories/topics"),
    retry,
  });
}

export function useMemoryTopic(code: string | null) {
  return useQuery({
    queryKey: memoryKeys.topic(code ?? ""),
    queryFn: () => http.get(`/v1/memories/topics/${encodeURIComponent(code!)}`),
    enabled: !!code,
    retry,
  });
}

export interface EntryQuery {
  status: "active" | "deleted" | "all";
  topic?: string;
  source?: string;
  q?: string;
  limit: number;
  offset: number;
}

export function useMemoryEntries(query: EntryQuery) {
  return useQuery({
    queryKey: memoryKeys.entries(query),
    queryFn: () =>
      http.get("/v1/memories/entries", {
        status: query.status,
        topic: query.topic,
        source: query.source,
        q: query.q,
        limit: query.limit,
        offset: query.offset,
      }),
    retry,
    placeholderData: (prev) => prev,
  });
}

export function useMemoryEntry(number: number | null) {
  return useQuery({
    queryKey: memoryKeys.entry(number ?? 0),
    queryFn: () => http.get(`/v1/memories/entries/${number}`),
    enabled: number !== null,
    retry,
  });
}

export function useMemoryRevisions(page: number) {
  return useQuery({
    queryKey: memoryKeys.revisions(page),
    queryFn: () =>
      http.get("/v1/memories/revisions", { limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }),
    retry,
    placeholderData: (prev) => prev,
  });
}

export function useMemorySettings() {
  return useQuery({
    queryKey: memoryKeys.settings,
    queryFn: () => http.get("/v1/memories/settings"),
    retry,
  });
}

export function useMemoryBackfills(unseen: boolean) {
  return useQuery({
    queryKey: memoryKeys.backfills(unseen),
    queryFn: () =>
      http.get("/v1/memories/backfills", { unseen: unseen || undefined }),
    retry: false,
    staleTime: 60_000,
  });
}

export const memoryApi = {
  addEntry: (body: { topic: string; content: string; topic_description?: string; resident?: boolean }) =>
    http.post("/v1/memories/entries", body),
  correctEntry: (number: number, body: { content: string; topic?: string }) =>
    http.patch(`/v1/memories/entries/${number}`, body),
  restoreEntry: (number: number, topic?: string) =>
    http.post(`/v1/memories/entries/${number}/restore`, topic ? { topic } : {}),
  purgeEntry: (number: number) => http.del(`/v1/memories/entries/${number}`),
  moveEntries: (entries: number[], toTopic: string) =>
    http.post("/v1/memories/moves", { entries, to_topic: toTopic }),
  updateTopic: (code: string, body: { description?: string; resident?: boolean }) =>
    http.patch(`/v1/memories/topics/${encodeURIComponent(code)}`, body),
  deleteTopic: (code: string) => http.del(`/v1/memories/topics/${encodeURIComponent(code)}`),
  undo: (revisionId: string) => http.post(`/v1/memories/revisions/${revisionId}/undo`),
  purgeAll: () => http.del("/v1/memories"),
  setPaused: (paused: boolean) => http.put("/v1/memories/settings", { paused }),
  markBackfillsSeen: (ids?: string[]) =>
    http.post("/v1/memories/backfills/seen", ids ? { ids } : {}),
};

export function useMemoryMutation<A, R>(fn: (arg: A) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: ROOT }),
  });
}

export type { ThreadBriefOut as SourceThread } from "@atlas/api-types/agent";

export function useSourceThreads(ids: string[]) {
  const wanted = [...ids].sort();
  return useQuery({
    queryKey: qk.threads.batch(wanted),
    queryFn: async () => {
      const { data } = await http.post("/v1/threads/batch", {
        ids: wanted,
      });
      return new Map(data.map((t) => [t.id, t]));
    },
    enabled: wanted.length > 0,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}

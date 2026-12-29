"use client";

import { ApiError, saveFile } from "@atlas/web-core";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { t } from "@/i18n";
import { http } from "@/lib/http";
import { qk } from "./keys";
import type {
  ThreadCreate,
} from "./types";

export interface ThreadFilter {
  q?: string;
  origin?: "direct" | "app";
}

export function useThreads(status?: string, filter: ThreadFilter = {}) {
  const { q, origin } = filter;
  return useInfiniteQuery({
    queryKey: [...qk.threads.list(status), { q, origin }],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      http.get("/v1/threads", { status, q: q || undefined, origin, cursor: pageParam, limit: 30 }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: (query) =>
      query.state.data?.pages.some((p) =>
        p.data.some((t) => t.last_run && UNFINISHED.has(t.last_run.status)),
      )
        ? 10_000
        : false,
  });
}

const UNFINISHED = new Set(["queued", "running", "suspended"]);

export { flattenMessages, useMessages, useThread } from "@atlas/chat-ui/src/api/threads";

export function useCreateThread() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ThreadCreate) => http.post("/v1/threads", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.threads.all }),
  });
}

export function useRenameThread(threadId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (title: string) =>
      http.patch(`/v1/threads/${threadId}`, { title }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.threads.all }),
  });
}

export function useDeleteThread() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (threadId: string) => http.del(`/v1/threads/${threadId}`),
    onSuccess: (_data, threadId) =>
      void qc.invalidateQueries({ queryKey: qk.threads.all, predicate: (q) => !q.queryKey.includes(threadId) }),
  });
}

export function useThreadFiles(threadId: string | undefined, running: boolean) {
  return useQuery({
    queryKey: ["threads", "files", threadId ?? ""],
    queryFn: () => http.get(`/v1/threads/${threadId}/files`),
    enabled: Boolean(threadId),
    refetchInterval: running ? 10_000 : false,
  });
}

export function usePreviewSession(threadId: string | undefined) {
  return useQuery({
    queryKey: ["threads", "preview", threadId ?? ""],
    queryFn: () => http.post(`/v1/threads/${threadId}/files/preview`),
    enabled: Boolean(threadId),
    staleTime: 50 * 60_000,
    refetchOnWindowFocus: false,
  });
}

export function previewFileUrl(baseUrl: string, path: string): string {
  return baseUrl + path.split("/").map(encodeURIComponent).join("/");
}

export class PreviewFetchError extends Error {
  constructor(readonly status: number) {
    super(status === 410 ? t("file.previewExpired") : status === 404 ? t("file.gone") : t("file.readFailedStatus", { status }));
  }
}

export interface PreviewText {
  text: string;
  truncated: boolean;
  total: number;
  binary: boolean;
}

export async function fetchPreviewText(url: string, maxBytes: number): Promise<PreviewText> {
  const res = await fetch(url, { headers: { Range: `bytes=0-${maxBytes - 1}` } });
  if (!res.ok) throw new PreviewFetchError(res.status);
  const bytes = new Uint8Array(await res.arrayBuffer());
  const range = res.headers.get("Content-Range");
  const total = range ? Number(range.split("/")[1]) : bytes.length;
  const binary = bytes.subarray(0, 8192).includes(0);
  const truncated = total > bytes.length;
  let text = binary ? "" : new TextDecoder("utf-8").decode(bytes);
  if (truncated && text.endsWith("\uFFFD")) text = text.slice(0, -1);
  return { text, truncated, total: Number.isFinite(total) ? total : bytes.length, binary };
}

export async function downloadThreadFile(threadId: string, path: string): Promise<void> {
  const { blob } = await http.file(`/v1/threads/${threadId}/files/download`, { query: { path } });
  saveFile(blob, path.split("/").pop() || "file");
}

export async function uploadThreadFile(threadId: string, file: File): Promise<string> {
  try {
    const query = { path: `uploads/${file.name}` };
    return (await http.putFile(`/v1/threads/${threadId}/files`, file, query)).path;
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    throw new ApiError(e.status, e.code, t("file.uploadFailed", { name: file.name, message: e.message }), e.details, e.requestId);
  }
}

export function withAttachments(text: string, paths: string[]): string {
  if (paths.length === 0) return text;
  return t("chat.withAttachments", { text, paths: paths.map((p) => `- ${p}`).join("\n") });
}

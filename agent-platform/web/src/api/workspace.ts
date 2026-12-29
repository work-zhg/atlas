"use client";

import { apiUrl, csrfHeaders, saveFile, toApiError } from "@atlas/web-core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { t } from "@/i18n";
import { API_BASE, http } from "@/lib/http";

export type {
  PreviewSessionOut as PreviewSession,
  WorkspaceDirOut as WorkspaceDir,
  WorkspaceEntryFile as WorkspaceFile,
  WorkspaceFolder,
  WorkspaceOut as WorkspaceOverview,
  WorkspaceRefsOut as WorkspaceRefs,
  WorkspaceSearchOut as WorkspaceSearch,
} from "@atlas/api-types/agent";

const KEY = ["workspace"] as const;

export function useWorkspaceOverview() {
  return useQuery({
    queryKey: [...KEY, "overview"],
    queryFn: () => http.get("/v1/workspace"),
  });
}

export function useWorkspaceDir(dir: string, hidden: boolean, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "dir", dir, hidden],
    queryFn: () => http.get("/v1/workspace/entries", { dir, hidden: hidden || undefined }),
    enabled,
  });
}

export function useWorkspaceSearch(q: string, hidden: boolean) {
  return useQuery({
    queryKey: [...KEY, "search", q, hidden],
    queryFn: () => http.get("/v1/workspace/search", { q, hidden: hidden || undefined }),
    enabled: q.trim().length > 0,
  });
}

const BATCH = 500;

async function inBatches<T>(all: string[], send: (part: string[]) => Promise<T>): Promise<T[]> {
  const out: T[] = [];
  for (let i = 0; i < all.length; i += BATCH) out.push(await send(all.slice(i, i + BATCH)));
  return out;
}

export function useWorkspaceRefs(paths: string[]) {
  return useQuery({
    queryKey: [...KEY, "refs", ...paths],
    queryFn: async () => {
      const parts = await inBatches(paths, (part) => http.post("/v1/workspace/refs", { paths: part }));
      return parts.flatMap((r) => r.threads);
    },
  });
}

export async function fetchFilesIn(dirs: string[]): Promise<string[]> {
  const parts = await inBatches(dirs, (part) => http.post("/v1/workspace/files/in", { dirs: part }));
  return parts.flatMap((r) => r.paths);
}

export function useWorkspacePreview(enabled: boolean) {
  return useQuery({
    queryKey: [...KEY, "preview"],
    queryFn: () => http.post("/v1/workspace/preview"),
    enabled,
    staleTime: 50 * 60_000,
    refetchOnWindowFocus: false,
  });
}

function useInvalidate() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: KEY });
}

export function useMakeFolder() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (path: string) => http.post("/v1/workspace/folders", { path }),
    onSuccess: invalidate,
  });
}

export function useMoveEntry() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: { src: string; dst: string }) => http.post("/v1/workspace/move", v),
    onSuccess: invalidate,
  });
}

export function useDeleteEntries() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (paths: string[]) => inBatches(paths, (part) => http.post("/v1/workspace/delete", { paths: part })),
    onSettled: invalidate,
  });
}

export function uploadWorkspaceFile(path: string, file: File, onProgress?: (p: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", apiUrl("/v1/workspace/files", { path }, API_BASE));
    for (const [k, v] of Object.entries(csrfHeaders())) xhr.setRequestHeader(k, v);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress?.(e.loaded / e.total);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve();
      void toApiError(new Response(xhr.responseText, { status: xhr.status })).then((e) => reject(e));
    };
    xhr.onerror = () => reject(new Error(t("upload.networkFailed")));
    xhr.send(file);
  });
}

async function saveAs(route: string, path: string, name: string): Promise<void> {
  saveFile((await http.file(route, { query: { path } })).blob, name);
}

export function downloadWorkspaceFile(path: string): Promise<void> {
  return saveAs("/v1/workspace/files/download", path, path.split("/").pop() || "file");
}

export function downloadWorkspaceZip(path: string): Promise<void> {
  return saveAs("/v1/workspace/zip", path, `${path.split("/").pop() || t("workspace.title")}.zip`);
}

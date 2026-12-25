"use client";

import { apiUrl } from "@atlas/web-core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { useAtlasClient, useAtlasHttp } from "../client";
import { qk } from "./keys";

export type { BrowserLoginOut as BrowserLogin, TakeoverLoginOut as TakeoverLogin } from "@atlas/api-types/agent";

interface TakeoverInput {
  runId: string;
  approvalId: string;
  note?: string;
}

export function useOpenTakeover() {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: ({ runId, approvalId }: TakeoverInput) =>
      http.post(`/v1/runs/${runId}/takeovers/${approvalId}/open`),
    onSuccess: (r) => void qc.invalidateQueries({ queryKey: qk.browser.status(r.thread_id) }),
  });
}

function useDecideTakeover(action: "hand-back" | "decline") {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: ({ runId, approvalId, note }: TakeoverInput) =>
      http.post(`/v1/runs/${runId}/takeovers/${approvalId}/${action}`, {
        note: note?.trim() || null,
      }),
    onSuccess: (_d, vars) => {
      void qc.invalidateQueries({ queryKey: qk.runs.detail(vars.runId) });
      void qc.invalidateQueries({ queryKey: qk.runs.approvals(vars.runId, vars.approvalId) });
      void qc.invalidateQueries({ queryKey: qk.browser.logins });
    },
  });
}

export const useHandBackTakeover = () => useDecideTakeover("hand-back");
export const useDeclineTakeover = () => useDecideTakeover("decline");

export function useBrowserStatus(threadId: string | undefined, enabled = true, running = false) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.browser.status(threadId ?? ""),
    queryFn: async () => {
      try {
        return await http.get(`/v1/threads/${threadId}/browser`);
      } catch {
        return { running: false };
      }
    },
    enabled: Boolean(threadId) && enabled,
    refetchInterval: running ? 5_000 : 30_000,
  });
}

export function useBrowserClipboard(threadId: string) {
  const http = useAtlasHttp();
  return useMemo(() => {
    const path = `/v1/threads/${threadId}/browser/clipboard` as const;
    return {
      write: (text: string) => http.put(path, { text }),
      read: async () => (await http.get(path)).text,
    };
  }, [http, threadId]);
}

export function useBrowserLogins() {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.browser.logins,
    queryFn: () => http.get("/v1/browser/logins"),
    select: (r) => r.items,
  });
}

export function useForgetLogin() {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: (site: string) => http.del(`/v1/browser/logins/${encodeURIComponent(site)}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.browser.logins }),
  });
}

export function useBrowserViewUrl(threadId: string | undefined): string | undefined {
  const { apiBase } = useAtlasClient();
  if (!threadId) return undefined;
  return apiUrl(`/v1/threads/${threadId}/browser/view`, undefined, apiBase).replace(/^http/, "ws");
}

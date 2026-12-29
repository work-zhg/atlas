import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { qk } from "@atlas/chat-ui/src/api/keys";
import type { AgentSpecIn, paths } from "@atlas/api-types/agent";
import type { Agent, Page, ThreadCreate } from "@atlas/chat-ui/src/api/types";
import { useAtlasHttp } from "@atlas/chat-ui/src/client";
import { ApiError, typedHttp, type ClientConfig } from "@atlas/web-core";

import { t } from "@/i18n";

export type {
  ChangeList as DeviceChanges,
  DeviceChoiceOut as DeviceChoice,
  DirPage as DeviceDirPage,
  MeOut as Me,
  PreviewSessionOut as PreviewSession,
  ProjectList as ProjectRoots,
  ThreadDeviceOut as ThreadDevice,
  WorkspaceDirOut as WorkspaceDir,
  WorkspaceFilesOut,
  WorkspaceOut as WorkspaceOverview,
  WorkspaceSearchOut as WorkspaceSearch,
} from "@atlas/api-types/agent";

export function useMe() {
  const http = useAtlasHttp();
  return useQuery({ queryKey: ["me"], queryFn: () => http.get("/v1/me"), staleTime: 60_000 });
}

export function useAgents() {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: [...qk.agents.list("enabled"), "mobile"],
    queryFn: async (): Promise<Page<Agent>> => {
      const data: Agent[] = [];
      let cursor: string | undefined;
      do {
        const page = await http.get("/v1/agents", { status: "enabled", limit: 200, cursor });
        data.push(...page.data);
        cursor = page.next_cursor ?? undefined;
      } while (cursor);
      return { data };
    },
    staleTime: 60_000,
  });
}

export function useAgent(agentId: string | undefined) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.agents.detail(agentId ?? ""),
    queryFn: () => http.get(`/v1/agents/${agentId}`),
    enabled: Boolean(agentId),
    staleTime: 60_000,
  });
}

export function useDefaultAgent() {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["agents", "default"],
    queryFn: async () => {
      try {
        return await http.get("/v1/agents/default");
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    staleTime: 60_000,
  });
}

export type AgentSpecView = Partial<Pick<AgentSpecIn, "kind" | "model" | "cli" | "approval" | "suggested_questions">>;

const UNFINISHED = new Set(["queued", "running", "suspended"]);

export function useThreads() {
  const http = useAtlasHttp();
  return useInfiniteQuery({
    queryKey: qk.threads.list(),
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => http.get("/v1/threads", { cursor: pageParam, limit: 30 }),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: (query) =>
      query.state.data?.pages.some((p) => p.data.some((t) => t.last_run && UNFINISHED.has(t.last_run.status)))
        ? 10_000
        : false,
  });
}

export function useCreateThread() {
  const http = useAtlasHttp();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ThreadCreate) => http.post("/v1/threads", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.threads.all }),
  });
}

export function useRenameThread(threadId: string) {
  const http = useAtlasHttp();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (title: string) => http.patch(`/v1/threads/${threadId}`, { title }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.threads.all }),
  });
}

export function useDeleteThread() {
  const http = useAtlasHttp();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (threadId: string) => http.del(`/v1/threads/${threadId}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.threads.all }),
  });
}

export function useThreadFiles(threadId: string | undefined, running: boolean, enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["threads", "files", threadId ?? ""],
    queryFn: () => http.get(`/v1/threads/${threadId}/files`),
    enabled: Boolean(threadId) && enabled,
    refetchInterval: running ? 10_000 : false,
  });
}

export function usePreviewSession(src: string | undefined) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: src === "ws" ? ["workspace", "preview"] : ["threads", "preview", src ?? ""],
    queryFn: () =>
      http.post(src === "ws" ? "/v1/workspace/preview" : `/v1/threads/${src}/files/preview`),
    enabled: Boolean(src),
    staleTime: 50 * 60_000,
    refetchOnWindowFocus: false,
  });
}

export function previewFileUrl(baseUrl: string, path: string): string {
  return baseUrl + path.split("/").map(encodeURIComponent).join("/");
}

export async function uploadThreadFile(
  client: ClientConfig,
  threadId: string,
  file: { name: string; body: Blob },
): Promise<string> {
  try {
    const query = { path: `uploads/${file.name}` };
    return (await typedHttp<paths>(client).putFile(`/v1/threads/${threadId}/files`, file.body, query)).path;
  } catch (e) {
    throw new Error(t("files.uploadFailed", { name: file.name, reason: (e as Error).message }));
  }
}

export function withAttachments(text: string, paths: string[]): string {
  if (paths.length === 0) return text;
  return t("chat.withAttachments", { text, paths: paths.map((p) => `- ${p}`).join("\n") });
}

export function useWorkspaceOverview(enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["workspace", "overview"],
    queryFn: () => http.get("/v1/workspace"),
    enabled,
  });
}

export function useWorkspaceDir(dir: string) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["workspace", "dir", dir, false],
    queryFn: () => http.get("/v1/workspace/entries", { dir }),
  });
}

export function useWorkspaceSearch(q: string) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["workspace", "search", q, false],
    queryFn: () => http.get("/v1/workspace/search", { q }),
    enabled: q.trim().length > 0,
  });
}

export function useDeviceChoices(cliType: string | undefined) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["devices", "choices", cliType ?? ""],
    queryFn: () => http.get("/v1/devices/choices", { cli_type: cliType }),
    enabled: Boolean(cliType),
    refetchInterval: 15_000,
  });
}

export function useDeviceProjects(deviceId: string | undefined, enabled: boolean) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["devices", "projects", deviceId ?? ""],
    queryFn: () => http.get(`/v1/devices/${deviceId}/projects`),
    enabled: Boolean(deviceId) && enabled,
  });
}

export function useDeviceChanges(threadId: string, enabled: boolean) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["devices", "changes", threadId],
    queryFn: () => http.get(`/v1/threads/${threadId}/device-files/changes`),
    enabled,
  });
}

export function useDeviceDir(threadId: string, path: string, enabled: boolean) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["devices", "dir", threadId, path],
    queryFn: () => http.get(`/v1/threads/${threadId}/device-files/list`, { path }),
    enabled,
  });
}

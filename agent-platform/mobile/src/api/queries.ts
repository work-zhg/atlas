/**
 * App 用到的 Atlas 接口（都是网页已经在用的，后端不为 App 加接口）。
 *
 * 对话本身的 hooks（会话、消息、发送、审批、取消、轨迹、反馈、模型）直接用 chat-ui 的，这里只放
 * 列表、新建、文件、工作空间、设备这些网页前端自己写的部分。
 */
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { qk } from "@atlas/chat-ui/src/api/keys";
import type { AgentSpecIn, paths } from "@atlas/api-types/agent";
import type { Agent, Page, ThreadCreate } from "@atlas/chat-ui/src/api/types";
import { useAtlasHttp } from "@atlas/chat-ui/src/client";
import { ApiError, typedHttp, type ClientConfig } from "@atlas/web-core";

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

// ── 智能体（只选不改）

/** 跟着 next_cursor 一页页取全：只取一页时，看得到的超过一页，常用的会从选择器里消失 */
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

/** 平台的默认智能体。没设、没启用、或我看不到它 → null */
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

/** 智能体配置里首页要用的几项。spec 在接口里是自由 dict：很早的智能体可能缺几项 */
export type AgentSpecView = Partial<Pick<AgentSpecIn, "kind" | "model" | "cli" | "approval" | "suggested_questions">>;

// ── 会话

const UNFINISHED = new Set(["queued", "running", "suspended"]);

/** 会话列表（侧边菜单）。有运行中 / 等你确认的会话时定时刷新状态点 */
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

/** 会话工作目录里的文件。运行中定时刷新（CLI 在 Pod 里直接写文件，平台侧没有事件） */
export function useThreadFiles(threadId: string | undefined, running: boolean, enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["threads", "files", threadId ?? ""],
    queryFn: () => http.get(`/v1/threads/${threadId}/files`),
    enabled: Boolean(threadId) && enabled,
    refetchInterval: running ? 10_000 : false,
  });
}

/**
 * 预览站点的入口。★ 令牌在 URL 路径里，后端空闲 1 小时才失效、每次访问都续期：50 分钟内复用同一个。
 * src = "ws" 是整个工作空间；否则是会话 id（根是这个会话的工作目录）。
 */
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

/** 站点里某个文件的地址。★ 逐段编码：中文、空格、#、? 都要转义，/ 不能转 */
export function previewFileUrl(baseUrl: string, path: string): string {
  return baseUrl + path.split("/").map(encodeURIComponent).join("/");
}

/** 发消息前添加的文件：放进会话工作目录的 uploads/ 下，返回它在工作目录里的路径 */
export async function uploadThreadFile(
  client: ClientConfig,
  threadId: string,
  file: { name: string; body: Blob },
): Promise<string> {
  try {
    const query = { path: `uploads/${file.name}` };
    return (await typedHttp<paths>(client).putFile(`/v1/threads/${threadId}/files`, file.body, query)).path;
  } catch (e) {
    throw new Error(`「${file.name}」上传失败：${(e as Error).message}`);
  }
}

/** 附件路径并进消息正文：智能体按路径去工作目录里读（同网页） */
export function withAttachments(text: string, paths: string[]): string {
  if (paths.length === 0) return text;
  return `${text}\n\n附件：\n${paths.map((p) => `- ${p}`).join("\n")}`;
}

// ── 工作空间（只看）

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

// ── 本机 CLI（设备）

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

/** 本机会话：电脑上还没提交的改动（打开时经设备网关现读） */
export function useDeviceChanges(threadId: string, enabled: boolean) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["devices", "changes", threadId],
    queryFn: () => http.get(`/v1/threads/${threadId}/device-files/changes`),
    enabled,
  });
}

/** 本机会话：电脑上某一层目录（逐层加载） */
export function useDeviceDir(threadId: string, path: string, enabled: boolean) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: ["devices", "dir", threadId, path],
    queryFn: () => http.get(`/v1/threads/${threadId}/device-files/list`, { path }),
    enabled,
  });
}

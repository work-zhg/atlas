/**
 * 定时任务的管理接口 —— 与 infra-platform/libs/jobs/src/atlas_jobs/routes.py 一一对应：
 *
 *   GET   {endpoint}      每个实例上的实例任务：周期、正在不在跑、下一轮、运行与失败次数、最近一轮
 *
 * endpoint = 宿主挂 JobRoutes 的位置（如 Atlas 是 `${API_BASE}/v1/jobs`）。
 * ★ 实例任务每个进程各跑一份：回应请求的那个实例现读，其余实例是它们最近一次上报的（约 10 秒一次）。
 * ★ 类型手写、跟着 routes.py 的 JobsOut / InstanceJobOut 改。
 */
import { useQuery } from "@tanstack/react-query";

export interface InstanceJobOut {
  type: string;
  /** 给人看的名字；为空就显示 type */
  description: string;
  /** instance = 每个实例各跑一份（集群任务实现后会有别的取值） */
  scope: "instance";
  /** 两轮之间隔多久（秒） */
  every: number;
  /** 每轮在 every 上随机加减的秒数 */
  jitter: number;
  running: boolean;
  /** 下一轮大约什么时候开始；正在跑时为空 */
  next_fire_at: string | null;
  runs: number;
  failures: number;
  /** 连续失败次数，成功一次就清零 */
  consecutive_failures: number;
  last_started_at: string | null;
  last_finished_at: string | null;
  last_duration_s: number | null;
  last_error: string | null;
}

export interface InstanceOut {
  instance: string;
  /** 下面的数是什么时候的 */
  reported_at: string;
  jobs: InstanceJobOut[];
}

export interface JobsOut {
  /** 回应这个请求的实例 */
  instance: string;
  /** 回应这个请求的实例上的情况 */
  jobs: InstanceJobOut[];
  /** 全部实例，含回应这个请求的；还没升级的后端没有这一项 */
  instances?: InstanceOut[];
}

/** 一个任务在一个实例上的情况 */
export interface JobReplica {
  instance: string;
  job: InstanceJobOut;
}

/** 列表的一行：一个任务，和它在每个实例上的情况（至少一个） */
export interface JobRow extends Pick<InstanceJobOut, "type" | "description" | "every" | "jitter"> {
  replicas: JobReplica[];
}

/** 按任务归拢。滚动发布时两个版本的任务不完全一样，只在有它的实例上列出来。 */
export function byJob(data: JobsOut): JobRow[] {
  const instances = data.instances ?? [{ instance: data.instance, jobs: data.jobs }];
  const rows = new Map<string, JobRow>();
  for (const { instance, jobs } of instances) {
    for (const job of jobs) {
      const row = rows.get(job.type) ?? { ...job, replicas: [] };
      row.replicas.push({ instance, job });
      rows.set(job.type, row);
    }
  }
  return [...rows.values()].sort((a, b) => a.type.localeCompare(b.type));
}

/** 接口在哪、每次请求带什么头。身份由宿主的会话 Cookie / 网关负责，组件不读环境变量。 */
export interface JobsClient {
  endpoint: string;
  headers?: () => Record<string, string>;
  /** 回 401 时换一个新的访问令牌（宿主的统一登录），返回 true 就重发一次 */
  refresh?: () => Promise<boolean>;
}

export class JobsError extends Error {
  readonly status: number;
  /** 这次请求的编号：服务端出错时显示给用户报修（@atlas/ui 的 errorText） */
  readonly requestId: string;

  constructor(status: number, message: string, requestId = "") {
    super(message);
    this.name = "JobsError";
    this.status = status;
    this.requestId = requestId;
  }
}

async function toError(res: Response): Promise<JobsError> {
  let message = `${res.status} ${res.statusText}`;
  let requestId = "";
  try {
    const body = (await res.json()) as {
      detail?: unknown;
      message?: unknown;
      error?: { message?: unknown };
      request_id?: string;
    };
    requestId = body.request_id ?? "";
    // 各宿主的错误体：FastAPI / 知识库 / 网关 {detail}；TeamFlow {code, message}；Atlas {error: {message}}
    if (typeof body.detail === "string") message = body.detail;
    else if (typeof body.message === "string") message = body.message;
    else if (typeof body.error?.message === "string") message = body.error.message;
  } catch {
    // 响应不是 JSON（如 502 网关页），保留状态码即可
  }
  // 5xx：服务端的故障用户处理不了，不给原文
  if (res.status >= 500) message = "系统忙不过来了，请稍后再试";
  return new JobsError(res.status, message, requestId);
}

export async function listJobs(client: JobsClient): Promise<JobsOut> {
  const send = () =>
    fetch(client.endpoint.replace(/\/+$/, ""), {
      credentials: "same-origin",
      headers: client.headers?.() ?? {},
    });
  let res = await send();
  if (res.status === 401 && client.refresh && (await client.refresh())) res = await send();
  if (!res.ok) throw await toError(res);
  return (await res.json()) as JobsOut;
}

/** 自动刷新的间隔；页面不在前台时 react-query 自己停 */
export const REFRESH_MS = 5000;

export function useJobs(client: JobsClient) {
  return useQuery({
    // 查询键带上 endpoint：同一页面嵌两个应用的任务也不会串缓存
    queryKey: ["atlas-jobs", client.endpoint],
    queryFn: () => listJobs(client),
    refetchInterval: REFRESH_MS,
    staleTime: 0,
    // 4xx 是业务结论（没权限），重试只会让人多等；不依赖宿主 QueryClient 的重试策略
    retry: (failureCount, error) => !(error instanceof JobsError && error.status < 500) && failureCount < 2,
  });
}

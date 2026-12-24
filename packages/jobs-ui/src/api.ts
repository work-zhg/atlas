/**
 * 定时任务的管理接口 —— 与 infra-platform/libs/jobs/src/atlas_jobs/routes.py 一一对应：
 *
 *   GET   {endpoint}      每个实例上的实例任务：周期、正在不在跑、下一轮、运行与失败次数、最近一轮
 *
 * endpoint = 宿主挂 JobRoutes 的位置（如 Atlas 是 `${API_BASE}/v1/jobs`）。
 * ★ 实例任务每个进程各跑一份：回应请求的那个实例现读，其余实例是它们最近一次上报的（约 10 秒一次）。
 * ★ 类型手写、跟着 routes.py 的 JobsOut / InstanceJobOut 改。
 */
import { makeHttp, webClient } from "@atlas/web-core";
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

/** 自动刷新的间隔；页面不在前台时 react-query 自己停 */
export const REFRESH_MS = 5000;

export function useJobs(endpoint: string) {
  return useQuery({
    // 查询键带上 endpoint：同一页面嵌两个应用的任务也不会串缓存
    queryKey: ["atlas-jobs", endpoint],
    queryFn: () => makeHttp(webClient(endpoint)).get<JobsOut>(""),
    refetchInterval: REFRESH_MS,
    staleTime: 0,
  });
}

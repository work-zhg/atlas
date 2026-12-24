/**
 * 定时任务的管理接口 —— 与 infra-platform/libs/jobs/src/atlas_jobs/routes.py 一一对应：
 *
 *   GET   {endpoint}      每个实例上的实例任务：周期、正在不在跑、下一轮、运行与失败次数、最近一轮
 *
 * endpoint = 宿主挂 JobRoutes 的位置（如 Atlas 是 `${API_BASE}/v1/jobs`）。
 * ★ 实例任务每个进程各跑一份：回应请求的那个实例现读，其余实例是它们最近一次上报的（约 10 秒一次）。
 * 库不属于任何一个服务，类型取一个挂了它的服务的（各服务的这个接口都一样）。
 */
import type { InstanceJobOut, InstanceOut, JobsOut, paths } from "@atlas/api-types/teamflow";
import { typedHttp, webClient } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";

export type { InstanceJobOut, InstanceOut, JobsOut };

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
  const rows = new Map<string, JobRow>();
  for (const { instance, jobs } of data.instances) {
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
    queryFn: () => typedHttp<paths, "/ops/v1/jobs">(webClient(endpoint)).get(""),
    refetchInterval: REFRESH_MS,
    staleTime: 0,
  });
}

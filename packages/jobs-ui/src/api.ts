import type { InstanceJobOut, InstanceOut, JobsOut, paths } from "@atlas/api-types/teamflow";
import { typedHttp, webClient } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";

export type { InstanceJobOut, InstanceOut, JobsOut };

export interface JobReplica {
  instance: string;
  job: InstanceJobOut;
}

export interface JobRow extends Pick<InstanceJobOut, "type" | "description" | "every" | "jitter"> {
  replicas: JobReplica[];
}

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

export const REFRESH_MS = 5000;

export function useJobs(endpoint: string) {
  return useQuery({
    queryKey: ["atlas-jobs", endpoint],
    queryFn: () => typedHttp<paths, "/ops/v1/jobs">(webClient(endpoint)).get(""),
    refetchInterval: REFRESH_MS,
    staleTime: 0,
  });
}

/**
 * 数据平台的运维接口（经系统代理，atlas_dataplatform/api/pipeline.py）：只有运行情况，没有业务数据。
 */
import type { BatchKind, Layer, RunStatus } from "@atlas/api-types/dataplatform";
import { PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { useAccess, useSystems, withCapability } from "@atlas/ops-ui";

import { pipelineOps } from "./api";

export type {
  AlertRow as PipelineAlert,
  BackfillOut as Backfill,
  BatchKind,
  BatchOut as Batch,
  BatchRunOut as Run,
  BatchStatus,
  FailureKind,
  OverviewOut as Overview,
  RunStatus,
  SourceRow as Source,
  TableRow,
} from "@atlas/api-types/dataplatform";

type PipelineApi = ReturnType<typeof pipelineOps>;

export const LAYER: Record<Layer, string> = { ods: "原始", dim: "维度", dwd: "明细", dws: "汇总" };

/** 声明了「同步与加工」能力的那个系统：接口从它走，能不能改看它的模块级别 */
export function usePipeline() {
  const { data: systems } = useSystems();
  const acc = useAccess();
  const system = withCapability(systems, "data_pipeline")[0];
  return { api: system ? pipelineOps(system.code) : undefined, writable: !!system && acc.write(system.module) };
}

/** 还在跑的时候隔几秒刷新一次；都停下来就不刷了 */
const LIVE_MS = 5_000;

function usePipelineQuery<T>(key: unknown[], fetch: (api: PipelineApi) => Promise<T>, live?: (data: T) => boolean, enabled = true) {
  const { api } = usePipeline();
  return useQuery({
    queryKey: ["pipeline", ...key],
    queryFn: () => fetch(api!),
    enabled: !!api && enabled,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (live && q.state.data && live(q.state.data) ? LIVE_MS : false),
  });
}

const at = (page: number) => ({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });
/** 还没到终点、会自己往下走的 */
const MOVING: RunStatus[] = ["queued", "running", "publishing"];

export const useOverview = () => usePipelineQuery(["overview"], (api) => api.get("/pipeline/overview"), (d) => d.latest?.status === "running");
export const useBatches = (kind: BatchKind | null, page: number) =>
  usePipelineQuery(["batches", kind, page], (api) => api.get("/pipeline/batches", { kind, ...at(page) }), (d) => d.data.some((b) => b.status === "running"));
export const useBatch = (id: string | undefined) =>
  usePipelineQuery(["batch", id], (api) => api.get(`/pipeline/batches/${id!}`), (d) => d.status === "running", !!id);
export const useRun = (id: string) => usePipelineQuery(["run", id], (api) => api.get(`/pipeline/runs/${id}`), (d) => MOVING.includes(d.status));
export const useTables = () => usePipelineQuery(["tables"], (api) => api.get("/pipeline/tables"));
export const useSources = () => usePipelineQuery(["sources"], (api) => api.get("/pipeline/sources"));
export const useAlerts = (page: number) => usePipelineQuery(["alerts", page], (api) => api.get("/pipeline/alerts", at(page)));
export const useBackfills = (page: number) =>
  usePipelineQuery(["backfills", page], (api) => api.get("/pipeline/backfills", at(page)), (d) => d.data.some((b) => b.status === "running"));

/**
 * 数据平台的运维接口（经系统代理，atlas_dataplatform/api/pipeline.py）：只有运行情况，没有业务数据。
 */
import { PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { sys } from "./api";
import { useAccess, useSystems, withCapability } from "./session";

export type RunStatus = "waiting" | "queued" | "running" | "publishing" | "succeeded" | "failed" | "cancelled";
export type BatchStatus = "running" | "done" | "stuck" | "cancelled";
export type BatchKind = "daily" | "backfill";
export type Layer = "ods" | "dim" | "dwd" | "dws";

export interface Page<T> {
  data: T[];
  total: number;
}

export interface Batch {
  batch_uuid: string;
  biz_date: string;
  kind: BatchKind;
  status: BatchStatus;
  opened_at: string;
  finished_at: string | null;
  total: number;
  succeeded: number;
  failed: number;
}

export interface Run {
  run_uuid: string;
  batch_uuid: string;
  /** 任务已经随版本撤掉时为空 */
  task: string | null;
  title: string;
  layer: Layer | null;
  biz_date: string;
  status: RunStatus;
  attempt_no: number;
  /** 等着自动重试：几点再来一次 */
  retry_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  progress_at: string | null;
  failure_kind: string | null;
  error: string | null;
}

export interface BatchDetail extends Batch {
  runs: (Run & { waits_for: string[] })[];
}

export interface RunDetail extends Run {
  attempts: {
    attempt_no: number;
    worker: string;
    outcome: "succeeded" | "failed" | "superseded" | null;
    started_at: string;
    finished_at: string | null;
    rows_read: number | null;
    rows_written: number | null;
    /** 业务库里已经查不到那天的样子，用的是哪一天的 */
    borrowed_from: string | null;
    error: string | null;
  }[];
  checks: { attempt_no: number; code: string; level: "block" | "warn"; passed: boolean; message: string }[];
}

export interface Overview {
  /** 按现在的时间，数据该到哪一天 */
  due: string;
  timezone: string;
  topics: { code: string; title: string; deadline: string; biz_date: string | null; released_at: string | null; behind: boolean; late: boolean }[];
  latest: Batch | null;
}

export interface TableRow {
  code: string;
  title: string;
  description: string;
  layer: Layer;
  published: boolean;
  latest: string | null;
  upstreams: string[];
}

export interface Source {
  source_uuid: string;
  code: string;
  status: "ok" | "unreachable" | "auth_failed";
  reason: string | null;
  checked_at: string | null;
}

export interface PipelineAlert {
  alert_uuid: string;
  kind: "late" | "stuck" | "fluctuation" | "source" | "recount";
  message: string;
  biz_date: string | null;
  batch_uuid: string | null;
  created_at: string;
}

export interface Backfill {
  backfill_uuid: string;
  tasks: string[];
  date_from: string;
  date_to: string;
  next_date: string | null;
  with_downstream: boolean;
  reason: string;
  operator: string;
  status: "running" | "done" | "cancelled";
  created_at: string;
}

export const LAYER: Record<Layer, string> = { ods: "原始", dim: "维度", dwd: "明细", dws: "汇总" };

/** 声明了「同步与加工」能力的那个系统：接口从它走，能不能改看它的模块级别 */
export function usePipeline() {
  const { data: systems } = useSystems();
  const acc = useAccess();
  const system = withCapability(systems, "data_pipeline")[0];
  return { api: system ? sys(system.code) : undefined, writable: !!system && acc.write(system.module) };
}

/** 还在跑的时候隔几秒刷新一次；都停下来就不刷了 */
const LIVE_MS = 5_000;

function usePipelineQuery<T>(key: unknown[], path: string, query?: Record<string, string | number | undefined>, live?: (data: T) => boolean, enabled = true) {
  const { api } = usePipeline();
  return useQuery({
    queryKey: ["pipeline", ...key],
    queryFn: () => api!.get<T>(`/pipeline${path}`, query),
    enabled: !!api && enabled,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (live && q.state.data && live(q.state.data) ? LIVE_MS : false),
  });
}

const at = (page: number) => ({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });

export const useOverview = () => usePipelineQuery<Overview>(["overview"], "/overview", undefined, (d) => d.latest?.status === "running");
export const useBatches = (kind: BatchKind | "", page: number) =>
  usePipelineQuery<Page<Batch>>(["batches", kind, page], "/batches", { kind, ...at(page) }, (d) => d.data.some((b) => b.status === "running"));
export const useBatch = (id: string | undefined) =>
  usePipelineQuery<BatchDetail>(["batch", id], `/batches/${id}`, undefined, (d) => d.status === "running", !!id);
export const useRun = (id: string) =>
  usePipelineQuery<RunDetail>(["run", id], `/runs/${id}`, undefined, (d) => ["queued", "running", "publishing"].includes(d.status));
export const useTables = () => usePipelineQuery<Page<TableRow>>(["tables"], "/tables");
export const useSources = () => usePipelineQuery<Page<Source>>(["sources"], "/sources");
export const useAlerts = (page: number) => usePipelineQuery<Page<PipelineAlert>>(["alerts", page], "/alerts", at(page));
export const useBackfills = (page: number) =>
  usePipelineQuery<Page<Backfill>>(["backfills", page], "/backfills", at(page), (d) => d.data.some((b) => b.status === "running"));

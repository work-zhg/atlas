import type { BatchKind, Every, Layer, RunStatus, ViewKind } from "@atlas/api-types/dataplatform";
import { PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { t } from "@/i18n";
import { pipeline } from "./api";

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

export const LAYER: Record<Layer, string> = { ods: t("layer.raw"), dim: t("layer.dimension"), dwd: t("layer.detail"), dws: t("layer.summary") };

export const BATCH_KIND: Record<BatchKind, string> = { daily: t("run.daily"), backfill: t("run.backfill"), live: t("run.live") };
export const VIEW: Record<ViewKind, string> = { tenant: t("table.forOrgs"), platform: t("table.forPlatform") };
export const EVERY: Record<Every, string> = { day: t("table.daily"), minutes: t("table.minutes") };

const LIVE_MS = 5_000;
const at = (page: number) => ({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });
const MOVING: RunStatus[] = ["queued", "running", "publishing"];

function usePipelineQuery<T>(key: unknown[], queryFn: () => Promise<T>, live?: (data: T) => boolean) {
  return useQuery({
    queryKey: ["pipeline", ...key],
    queryFn,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (live && q.state.data && live(q.state.data) ? LIVE_MS : false),
  });
}

export const useOverview = () => usePipelineQuery(["overview"], () => pipeline.get("/pipeline/overview"), (d) => d.latest?.status === "running");
export const useBatches = (kind: BatchKind | undefined, page: number) =>
  usePipelineQuery(["batches", kind, page], () => pipeline.get("/pipeline/batches", { kind, ...at(page) }), (d) => d.data.some((b) => b.status === "running"));
export const useBatch = (id: string) => usePipelineQuery(["batch", id], () => pipeline.get(`/pipeline/batches/${id}`), (d) => d.status === "running");
export const useRun = (id: string) => usePipelineQuery(["run", id], () => pipeline.get(`/pipeline/runs/${id}`), (d) => MOVING.includes(d.status));
export const useTables = () => usePipelineQuery(["tables"], () => pipeline.get("/pipeline/tables"));
export const useSources = () => usePipelineQuery(["sources"], () => pipeline.get("/pipeline/sources"));
export const useAlerts = (page: number) => usePipelineQuery(["alerts", page], () => pipeline.get("/pipeline/alerts", at(page)));
export const useBackfills = (page: number) =>
  usePipelineQuery(["backfills", page], () => pipeline.get("/pipeline/backfills", at(page)), (d) => d.data.some((b) => b.status === "running"));

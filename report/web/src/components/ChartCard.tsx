"use client";

import { errorText, Icon } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueries, useQuery } from "@tanstack/react-query";
import { Tooltip } from "antd";
import type { CSSProperties, ReactNode } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { clock } from "@/lib/format";
import type { BoardStyle, Chart, Dashboard, Failure, QueryOut, QueryResult } from "@/lib/types";

import { ChartBody } from "./ChartBody";
import { FailureView } from "./common";

export function cardStyle(board: BoardStyle, chart: Chart): CSSProperties {
  const own = chart.card_style ?? {};
  return {
    background: own.bg ?? board.cardBg ?? "#ffffff",
    borderRadius: board.radius ?? 12,
    border: board.border === false ? "1px solid transparent" : "1px solid var(--line)",
    boxShadow: board.shadow ? "var(--shadow-md)" : undefined,
  };
}

export function titleStyle(board: BoardStyle, chart: Chart): CSSProperties {
  const own = chart.card_style ?? {};
  return {
    fontSize: own.size ?? board.titleSize ?? 14,
    fontWeight: own.weight ?? board.titleWeight ?? 600,
    color: own.color ?? board.titleColor ?? "var(--fg)",
    textAlign: own.align ?? board.titleAlign ?? "left",
  };
}

const LIVE_MS = 30_000;

export function isLive(board: Pick<Dashboard, "datasets">, chart: Chart): boolean {
  return !!board.datasets[chart.query.dataset]?.promql;
}

const waiting = (failure: Failure) => failure.code === "BUSY";

function chartQuery(dashboard: string, chart: Chart, filters: Record<string, unknown>, nonce: number, live: boolean) {
  return {
    queryKey: ["chart", dashboard, chart.chart_uuid, JSON.stringify(chart.query), JSON.stringify(chart.view.options ?? {}), filters, nonce],
    queryFn: () =>
      api.post("/query", {
        dashboard,
        chart: chart.chart_uuid,
        filters,
        refresh: nonce > 0 && !live,
      }),
  };
}

export function useDataUntil(board: Dashboard, filters: Record<string, unknown>, nonce: number): { until: string | null; late: boolean } {
  return useQueries({
    queries: board.charts.map((c) => ({ ...chartQuery(board.dashboard_uuid, c, filters, nonce, isLive(board, c)), enabled: false })),
    combine: (all) => {
      const seen = all.flatMap(({ data }) => (data?.ok && data.result?.data_until ? [data.result] : []));
      const oldest = seen.map((r) => r.data_until!).sort((a, b) => Date.parse(a) - Date.parse(b))[0];
      return { until: oldest ?? null, late: seen.some((r) => r.late) };
    },
  });
}

export function useChartData(
  dashboard: string,
  chart: Chart,
  filters: Record<string, unknown>,
  nonce: number,
  live: boolean,
) {
  const staleTime = live ? LIVE_MS / 2 : 60_000;
  const main = useQuery({
    ...chartQuery(dashboard, chart, filters, nonce, live),
    staleTime,
    refetchInterval: (q) => (q.state.data && !q.state.data.ok && waiting(q.state.data.failure) ? 2000 : live && LIVE_MS),
  });
  const wantSpark = chart.view.type === "Kpi" && !!chart.view.options?.spark;
  const spark = useQuery({
    queryKey: ["spark", dashboard, chart.chart_uuid, JSON.stringify(chart.query), filters, nonce],
    queryFn: () =>
      api.post("/query", { dashboard, chart: chart.chart_uuid, filters, variant: "spark" }),
    enabled: wantSpark,
    staleTime,
    refetchInterval: live && LIVE_MS,
  });
  return { main, spark: wantSpark && spark.data?.ok ? spark.data.result : null };
}

export function ChartCard({
  dashboard,
  chart,
  board,
  filters,
  nonce,
  live,
  actions,
  head,
  children,
  style,
  ...rest
}: {
  dashboard: string;
  chart: Chart;
  board: BoardStyle;
  filters: Record<string, unknown>;
  nonce: number;
  live: boolean;
  actions?: ReactNode;
  head?: ReactNode;
  children?: ReactNode;
  style?: CSSProperties;
} & Record<`data-${string}`, string | undefined>) {
  const { main, spark } = useChartData(dashboard, chart, filters, nonce, live);
  const out = main.data;
  const showTitle = chart.card_style?.show !== false;
  return (
    <div className="rp-card" style={{ ...cardStyle(board, chart), ...style }} {...rest}>
      {(showTitle || actions || head) && (
        <div className="rp-card-head">
          {head}
          {showTitle && (
            <span className="rp-card-title" style={titleStyle(board, chart)} title={chart.title}>
              {chart.title}
            </span>
          )}
          {!showTitle && <span className="rp-grow" />}
          {out && out.skipped.length > 0 && (
            <Tooltip
              title={
                <>
                  {t("chart.skippedTitle")}
                  {out.skipped.map((s) => (
                    <div key={s.filter}>
                      {t("chart.skippedReason", { title: s.title, reason: s.reason })}
                    </div>
                  ))}
                </>
              }
            >
              <span className="rp-skip" aria-label={t("chart.hasSkipped")}>
                <Icon name="filter" size={13} />
              </span>
            </Tooltip>
          )}
          {main.isRefetchError && (
            <Tooltip title={t("chart.staleData", { time: clock(new Date(main.dataUpdatedAt).toISOString()) })}>
              <span className="rp-skip rp-bad" aria-label={t("chart.refreshFailed")}>
                <Icon name="warn" size={13} />
              </span>
            </Tooltip>
          )}
          {out?.ok && out.result?.truncated && !(chart.query.sort && out.result.limit === chart.query.limit) && (
            <Tooltip title={t("chart.limited", { limit: out.result.limit })}>
              <span className="rp-skip">
                <Icon name="warn" size={13} />
              </span>
            </Tooltip>
          )}
          {actions && <span className="rp-card-acts">{actions}</span>}
        </div>
      )}
      <div className="rp-card-body" style={{ minHeight: chart.view.type === "Kpi" ? undefined : chart.height }}>
        <Body chart={chart} loading={main.isLoading} fetching={main.isFetching} error={main.error} out={out} spark={spark} onRetry={() => void main.refetch()} />
      </div>
      {children}
    </div>
  );
}

function Body({
  chart,
  loading,
  fetching,
  error,
  out,
  spark,
  onRetry,
}: {
  chart: Chart;
  loading: boolean;
  fetching: boolean;
  error: unknown;
  out: QueryOut | undefined;
  spark: QueryResult | null;
  onRetry: () => void;
}) {
  const h = chart.view.type === "Kpi" ? undefined : chart.height;
  if (loading || !out) {
    if (error) {
      return (
        <div className="rp-msg" style={{ height: h }}>
          <b>{t("common.loadFailed")}</b>
          <span className="s">{fetchErrorText(error)}</span>
          <a onClick={onRetry}>{t("common.retry")}</a>
        </div>
      );
    }
    return (
      <div className="rp-msg" style={{ height: h }}>
        <span className="rp-spin" />
      </div>
    );
  }
  if (!out.ok) {
    return (
      <div className={h === undefined ? "rp-kpi-msg" : undefined} style={{ height: h }}>
        <FailureView
          failure={out.failure}
          small={chart.view.type === "Kpi" && chart.width <= 2}
          onRetry={onRetry}
          retrying={fetching}
        />
      </div>
    );
  }
  if (!out.result) return null;
  return <ChartBody view={chart.view} result={out.result} spark={spark} height={chart.height} />;
}

function fetchErrorText(error: unknown): ReactNode {
  if (error instanceof ApiError) return errorText(error);
  return t("chart.offline");
}

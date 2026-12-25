"use client";

/**
 * 看板上的一张卡片：自己取数（每张图一个请求，浏览器并行），取不到就在图上说一句原因，看板其他部分照常。
 *
 * ★ 看的人改了筛选只随请求带来，不存；同一条查询报表服务里所有人共用 5 分钟（指标库的 15 秒）。
 * ★ 指标库的图（live）看板开着就每 30 秒自己再取一次；页面切到后台时停。刷新失败时图上还是上一次的数，
 *   标题旁边要说清楚是什么时候的，不能让人以为是现在的。
 * ★ 指标卡要迷你趋势时再发一个 spark 请求（第一个指标按时间）。
 */
import { errorText, Icon } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";
import { Tooltip } from "antd";
import type { CSSProperties, ReactNode } from "react";

import { api } from "@/lib/api";
import { clock } from "@/lib/format";
import type { BoardStyle, Chart, Dashboard, QueryOut, QueryResult } from "@/lib/types";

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

/** 指标库多久采集一次，看板就多久刷新一次 */
const LIVE_MS = 30_000;

/** 这张图的数从指标库来 */
export function isLive(board: Pick<Dashboard, "datasets">, chart: Chart): boolean {
  return board.datasets[chart.query.dataset]?.source === "promql";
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
    queryKey: ["chart", dashboard, chart.chart_uuid, JSON.stringify(chart.query), JSON.stringify(chart.view.options ?? {}), filters, nonce],
    queryFn: () =>
      api.post("/query", {
        dashboard,
        chart: chart.chart_uuid,
        filters,
        refresh: nonce > 0 && !live,
      }),
    staleTime,
    // 排队中：稍后重发同一个请求（前面的人多半已经把结果放进缓存）
    refetchInterval: (q) =>
      q.state.data && !q.state.data.ok && q.state.data.failure.code === "BUSY" ? 2000 : live && LIVE_MS,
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
                  不受这些筛选影响：
                  {out.skipped.map((s) => (
                    <div key={s.filter}>
                      {s.title}：{s.reason}
                    </div>
                  ))}
                </>
              }
            >
              <span className="rp-skip" aria-label="有筛选不影响这张图">
                <Icon name="filter" size={13} />
              </span>
            </Tooltip>
          )}
          {main.isRefetchError && (
            <Tooltip title={`刷新失败，这是 ${clock(new Date(main.dataUpdatedAt).toISOString())} 的数据`}>
              <span className="rp-skip rp-bad" aria-label="刷新失败">
                <Icon name="warn" size={13} />
              </span>
            </Tooltip>
          )}
          {/* 排了序、取的就是作者自己定的条数 = 前 N 名，不算截断 */}
          {out?.ok && out.result?.truncated && !(chart.query.sort && out.result.limit === chart.query.limit) && (
            <Tooltip title={`仅显示前 ${out.result.limit} 行`}>
              <span className="rp-skip">
                <Icon name="warn" size={13} />
              </span>
            </Tooltip>
          )}
          {actions && <span className="rp-card-acts">{actions}</span>}
        </div>
      )}
      <div className="rp-card-body" style={{ minHeight: chart.view.type === "Kpi" ? undefined : chart.height }}>
        <Body chart={chart} loading={main.isLoading} error={main.error} out={out} spark={spark} onRetry={() => void main.refetch()} />
      </div>
      {children}
    </div>
  );
}

function Body({
  chart,
  loading,
  error,
  out,
  spark,
  onRetry,
}: {
  chart: Chart;
  loading: boolean;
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
          <b>取数失败</b>
          <span className="s">{fetchErrorText(error)}</span>
          <a onClick={onRetry}>重试</a>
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
      <div style={{ height: h }}>
        <FailureView failure={out.failure} small={chart.view.type === "Kpi" && chart.width <= 2} />
      </div>
    );
  }
  if (!out.result) return null;
  return <ChartBody view={chart.view} result={out.result} spark={spark} height={chart.height} />;
}

/**
 * 取数失败给用户看的话：按错误类型说中文，不露浏览器的原始报错（「Failed to fetch」）——
 * 产品走查 2026-12-17 #18。接口回了错误的（ApiError）用接口给的中文说明。
 */
function fetchErrorText(error: unknown): ReactNode {
  if (error instanceof ApiError) return errorText(error);
  // 没拿到响应：断网、网关超时、服务没起来
  return "连不上报表服务，请检查网络后重试";
}

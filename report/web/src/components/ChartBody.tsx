"use client";

/**
 * 一张图的图表区：统计图交给 @ant-design/plots（和 Atlas 对话里的图表卡片同一个库、同一套写法），
 * 指标卡、表格自己画。数值都按这张图里每个指标的显示名和格式（不设就按数据类型的默认格式）。
 *
 * ★ 图表库体积大：第一次需要时才 import()，之后复用。
 */
import { DataTable, Icon, LOCAL_PAGING } from "@atlas/ui";
import { Component, memo, useEffect, useMemo, useState, type ComponentType, type ReactNode } from "react";

import { EMPTY_TEXT, plotConfig } from "@/lib/charts";
import { formatValue, metricLook } from "@/lib/format";
import type { ChartViewSpec, QueryResult } from "@/lib/types";

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 每种图的配置不同
type Plots = Record<string, ComponentType<any>>;
let loading: Promise<Plots> | null = null;

/** 看板、编辑器一打开就开始下载图表库，和取数并行（不等数回来才下载） */
export function preloadCharts(): void {
  void loadPlots().catch(() => undefined);
}

function loadPlots(): Promise<Plots> {
  if (!loading) {
    loading = import("@ant-design/plots").then((m) => m as unknown as Plots);
    loading.catch(() => {
      loading = null;
    });
  }
  return loading;
}

export function ChartBody({
  view,
  result,
  spark,
  height,
}: {
  view: ChartViewSpec;
  result: QueryResult;
  spark?: QueryResult | null;
  height: number;
}) {
  if (!result.rows.length) {
    return (
      <div className="rp-msg" style={{ height: view.type === "Kpi" ? undefined : height }}>
        <span className="rp-muted">暂无数据</span>
      </div>
    );
  }
  if (view.type === "Kpi") return <KpiView view={view} result={result} spark={spark ?? null} />;
  if (view.type === "Table") return <TableView view={view} result={result} height={height} />;
  return <PlotView view={view} result={result} height={height} />;
}

function PlotView({ view, result, height }: { view: ChartViewSpec; result: QueryResult; height: number }) {
  const [lib, setLib] = useState<Plots | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const config = useMemo(() => plotConfig(view, result), [view, result]);
  useEffect(() => {
    let alive = true;
    loadPlots().then(
      (l) => alive && setLib(l),
      () => alive && setFailed("图表库加载失败，刷新页面再试"),
    );
    return () => {
      alive = false;
    };
  }, []);
  if (failed || !config) {
    return (
      <div className="rp-msg" style={{ height }}>
        <b>{failed ?? "这种图要的字段还没放齐"}</b>
      </div>
    );
  }
  if (!lib) {
    return (
      <div className="rp-msg" style={{ height }}>
        <span className="rp-spin" />
      </div>
    );
  }
  const Comp = lib[view.type];
  if (!Comp) return <div className="rp-msg">图表库里没有 {view.type}</div>;
  return (
    <Boundary key={JSON.stringify(view)}>
      <Plot Comp={Comp} props={{ ...config, autoFit: true, height, animate: false }} />
    </Boundary>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 配置按图表种类不同
const Plot = memo(function Plot({ Comp, props }: { Comp: ComponentType<any>; props: Record<string, unknown> }) {
  return <Comp {...props} />;
});

class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? <div className="rp-msg">这张图画不出来，换一种形式试试</div> : this.props.children;
  }
}

/** 指标卡：一个关键数字；可以和去年同期或上一段时间比，带迷你趋势。过了参考线数字变红，并写明过了哪条 */
function KpiView({ view, result, spark }: { view: ChartViewSpec; result: QueryResult; spark: QueryResult | null }) {
  const col = result.columns.find((c) => c.kind === "metric");
  const idx = col ? result.columns.indexOf(col) : -1;
  if (!col || idx < 0) return <div className="rp-msg">还没放指标</div>;
  const look = metricLook(view.metric_props, col.metric, col.label, col.data_type);
  const value = result.rows[0]?.[idx];
  const prev = result.compare_rows?.[0]?.[idx];
  const compare = view.options?.compare;
  let delta: ReactNode = null;
  if (compare && result.compare_note) {
    delta = <span className="rp-muted">{result.compare_note}</span>;
  } else if (compare && typeof value === "number" && typeof prev === "number" && prev !== 0) {
    const pct = col.data_type === "percent" || look.fmt.type === "percent";
    // 按显示的一位小数判涨跌：舍入后是 0 就是持平，不显示「−0.0」
    const diff = Math.round((pct ? (value - prev) * 100 : ((value - prev) / Math.abs(prev)) * 100) * 10) / 10;
    const up = diff > 0;
    const good = view.options?.upBad ? !up : up;
    const text = pct ? `${up ? "+" : "−"}${Math.abs(diff).toFixed(1)} 个百分点` : `${up ? "+" : "−"}${Math.abs(diff).toFixed(1)}%`;
    delta = (
      <>
        {diff === 0 ? (
          <span style={{ fontWeight: 600 }}>持平</span>
        ) : (
          <span style={{ color: good ? "var(--success)" : "var(--danger)", fontWeight: 600 }}>
            {up ? "↑" : "↓"} {text}
          </span>
        )}
        <span className="rp-muted">{compare === "yoy" ? "同比" : "环比"}</span>
      </>
    );
  }
  const refs = [...(view.options?.refs ?? [])].sort((a, b) => a.value - b.value);
  const over = typeof value === "number" ? refs.filter((r) => value > r.value).at(-1) : undefined;
  return (
    <div className="rp-kpi">
      {/* 参考线的说明和数字同一行：不然这张卡片比旁边的高一截 */}
      <div className="rp-row rp-wrap" style={{ alignItems: "baseline", columnGap: 8, rowGap: 0 }}>
        <span className="v" style={over ? { color: "var(--danger)" } : undefined}>
          {formatValue(value, look.fmt)}
        </span>
        {over ? (
          <span className="d" style={{ color: "var(--danger)" }}>
            <Icon name="warn" size={13} /> 超过{over.label}
          </span>
        ) : (
          refs[0] && <span className="d rp-muted">{refs[0].label}</span>
        )}
      </div>
      {delta && <span className="d">{delta}</span>}
      {view.options?.spark && spark && spark.rows.length > 1 && <Spark result={spark} />}
    </div>
  );
}

/** 没有数的地方断开，不当成 0 */
function Spark({ result }: { result: QueryResult }) {
  const values = result.rows.map((r) => (typeof r[1] === "number" ? r[1] : null));
  const known = values.filter((v) => v !== null);
  if (known.length < 2) return null;
  const w = 180;
  const h = 30;
  const min = Math.min(...known);
  const span = Math.max(...known) - min || 1;
  const lines: [number, number][][] = [[]];
  values.forEach((v, i) => {
    if (v === null) lines.push([]);
    else lines[lines.length - 1]!.push([(i / (values.length - 1)) * (w - 6) + 3, h - 3 - ((v - min) / span) * (h - 6)]);
  });
  const last = lines.filter((l) => l.length > 0).at(-1)!.at(-1)!;
  return (
    <svg className="rp-spark" width="100%" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" height={h} aria-hidden>
      {lines.map((l, i) => (
        <polyline
          key={i}
          points={l.map((p) => p.join(",")).join(" ")}
          fill="none"
          stroke="#94a3b8"
          strokeWidth={1.5}
          vectorEffect="non-scaling-stroke"
        />
      ))}
      <circle cx={last[0]} cy={last[1]} r={3} fill="var(--primary)" />
    </svg>
  );
}

function TableView({ view, result, height }: { view: ChartViewSpec; result: QueryResult; height: number }) {
  const looks = result.columns.map((c) =>
    c.kind === "metric" ? metricLook(view.metric_props, c.metric, c.label, c.data_type) : null,
  );
  const rows = useMemo(() => result.rows.map((row, i) => ({ row, i })), [result.rows]);
  return (
    <DataTable
      inset
      rowKey="i"
      dataSource={rows}
      // 图表的结果随图一次取回（行数有上限），翻页在本地；卡片里地方小，一页多放一些
      pagination={{ ...LOCAL_PAGING, pageSize: 50 }}
      scroll={{ x: "max-content", y: Math.max(120, height - 40) }}
      columns={result.columns.map((c, idx) => ({
        key: c.key,
        title: looks[idx]?.label ?? c.label,
        align: c.kind === "metric" ? ("right" as const) : ("left" as const),
        sorter: (a: { row: unknown[] }, b: { row: unknown[] }) => {
          const x = a.row[idx];
          const y = b.row[idx];
          return typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
        },
        render: (_: unknown, r: { row: unknown[] }) => {
          const v = r.row[idx];
          const look = looks[idx];
          return look ? formatValue(v, look.fmt) : v === null || v === undefined ? EMPTY_TEXT : String(v);
        },
      }))}
    />
  );
}

"use client";

import { DataTable, Icon, LOCAL_PAGING } from "@atlas/ui";
import { Component, memo, useEffect, useMemo, useState, type ComponentType, type ReactNode } from "react";

import { t } from "@/i18n";
import { EMPTY_TEXT, plotConfig } from "@/lib/charts";
import { formatValue, metricLook } from "@/lib/format";
import type { ChartViewSpec, QueryResult } from "@/lib/types";

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 每种图的配置不同
type Plots = Record<string, ComponentType<any>>;
let loading: Promise<Plots> | null = null;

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

interface ChartBodyProps {
  view: ChartViewSpec;
  result: QueryResult;
  spark?: QueryResult | null;
  height: number;
}

export function ChartBody(props: ChartBodyProps) {
  return (
    <>
      {props.result.unpriced && <div className="rp-note">{t("chart.unpriced")}</div>}
      <Shown {...props} />
    </>
  );
}

function Shown({ view, result, spark, height }: ChartBodyProps) {
  if (!result.rows.length) {
    return (
      <div className="rp-msg" style={{ height: view.type === "Kpi" ? undefined : height }}>
        <span className="rp-muted">{t("chart.noData")}</span>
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
      () => alive && setFailed(t("chart.loadFailed")),
    );
    return () => {
      alive = false;
    };
  }, []);
  if (failed || !config) {
    return (
      <div className="rp-msg" style={{ height }}>
        <b>{failed ?? t("chart.incomplete")}</b>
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
  if (!Comp) return <div className="rp-msg">{t("chart.unsupported", { type: view.type })}</div>;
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
    return this.state.failed ? <div className="rp-msg">{t("chart.cantShow")}</div> : this.props.children;
  }
}

function KpiView({ view, result, spark }: { view: ChartViewSpec; result: QueryResult; spark: QueryResult | null }) {
  const col = result.columns.find((c) => c.kind === "metric");
  const idx = col ? result.columns.indexOf(col) : -1;
  if (!col || idx < 0) return <div className="rp-msg">{t("chart.noMetric")}</div>;
  const look = metricLook(view.metric_props, col.metric, col.label, col.data_type, col.unit);
  const value = result.rows[0]?.[idx];
  const prev = result.compare_rows?.[0]?.[idx];
  const compare = view.options?.compare;
  let delta: ReactNode = null;
  if (compare && result.compare_note) {
    delta = <span className="rp-muted">{result.compare_note}</span>;
  } else if (compare && typeof value === "number" && typeof prev === "number" && prev !== 0) {
    const pct = col.data_type === "percent" || look.fmt.type === "percent";
    const diff = Math.round((pct ? (value - prev) * 100 : ((value - prev) / Math.abs(prev)) * 100) * 10) / 10;
    const up = diff > 0;
    const good = view.options?.upBad ? !up : up;
    const text = pct ? t("chart.points", { sign: up ? "+" : "−", diff: Math.abs(diff).toFixed(1) }) : `${up ? "+" : "−"}${Math.abs(diff).toFixed(1)}%`;
    delta = (
      <>
        {diff === 0 ? (
          <span style={{ fontWeight: 600 }}>{t("chart.flat")}</span>
        ) : (
          <span style={{ color: good ? "var(--success)" : "var(--danger)", fontWeight: 600 }}>
            {up ? "↑" : "↓"} {text}
          </span>
        )}
        <span className="rp-muted">{compare === "yoy" ? t("chart.yearOverYear") : t("chart.periodOverPeriod")}</span>
      </>
    );
  }
  const refs = [...(view.options?.refs ?? [])].sort((a, b) => a.value - b.value);
  const over = typeof value === "number" ? refs.filter((r) => value > r.value).at(-1) : undefined;
  return (
    <div className="rp-kpi">
      <div className="rp-row rp-wrap" style={{ alignItems: "baseline", columnGap: 8, rowGap: 0 }}>
        <span className="v" style={over ? { color: "var(--danger)" } : undefined}>
          {formatValue(value, look.fmt)}
        </span>
        {over ? (
          <span className="d" style={{ color: "var(--danger)" }}>
            <Icon name="warn" size={13} /> {t("chart.over", { label: over.label })}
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

function headLook(props: ChartViewSpec["metric_props"], c: QueryResult["columns"][number]) {
  const look = metricLook(props, c.metric, c.label, c.data_type);
  const given = c.metric && props?.[c.metric]?.fmt;
  return c.unit && !given && look.fmt.type === "number" ? { ...look, label: t("field.withUnit", { title: look.label, unit: c.unit }) } : look;
}

function TableView({ view, result, height }: { view: ChartViewSpec; result: QueryResult; height: number }) {
  const looks = result.columns.map((c) =>
    c.kind === "metric" ? headLook(view.metric_props, c) : null,
  );
  const rows = useMemo(() => result.rows.map((row, i) => ({ row, i })), [result.rows]);
  return (
    <DataTable
      inset
      rowKey="i"
      dataSource={rows}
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

import { palette } from "@atlas/ui";

import { t } from "../i18n";
import { formatValue, metricLook } from "./format";
import type { ChartType, ChartViewSpec, QueryResult, RefLine } from "./types";

const CATEGORY = [
  palette.primary,
  "#0EA5E9",
  "#F59E0B",
  "#EC4899",
  "#8B5CF6",
  "#10B981",
  "#EF4444",
  "#14B8A6",
  "#F97316",
  "#64748B",
];

const NEAR: [number, number][] = [
  [5, 7],
  [2, 8],
  [6, 8],
  [0, 4],
  [3, 6],
  [1, 7],
];
const near = (a: number, b: number) => NEAR.some(([x, y]) => (x === a && y === b) || (x === b && y === a));

export interface Slot {
  key: string;
  label: string;
  hint: string;
  kind: "dim" | "metric";
  min: number;
  max: number;
}

export interface ChartTypeInfo {
  type: ChartType;
  label: string;
  use: string;
  slots: Slot[];
}

const X: Slot = { key: "x", label: t("shelf.xAxis"), hint: t("shelf.xAxisNote"), kind: "dim", min: 1, max: 1 };
const Y4: Slot = { key: "y", label: t("shelf.yAxis"), hint: t("shelf.yAxisNote"), kind: "metric", min: 1, max: 4 };
const Y1: Slot = { key: "y", label: t("field.number"), hint: t("field.number"), kind: "metric", min: 1, max: 1 };
const COLOR: Slot = {
  key: "color",
  label: t("shelf.series"),
  hint: t("shelf.seriesNote"),
  kind: "dim",
  min: 0,
  max: 1,
};

export const CHART_TYPES: ChartTypeInfo[] = [
  { type: "Line", label: t("chartType.line"), use: t("chartType.lineNote"), slots: [X, Y4, COLOR] },
  { type: "Area", label: t("chartType.area"), use: t("chartType.areaNote"), slots: [X, Y4, COLOR] },
  { type: "Column", label: t("chartType.column"), use: t("chartType.columnNote"), slots: [X, Y4, COLOR] },
  { type: "Bar", label: t("chartType.bar"), use: t("chartType.barNote"), slots: [{ ...X, label: t("shelf.category"), hint: t("chart.dimension") }, Y1] },
  { type: "Pie", label: t("chartType.pie"), use: t("chartType.pieNote"), slots: [{ ...X, label: t("shelf.category"), hint: t("chart.dimension") }, { ...Y1, label: t("common.size") }] },
  {
    type: "Scatter",
    label: t("chartType.scatter"),
    use: t("chartType.scatterNote"),
    slots: [
      { ...X, key: "point", label: t("shelf.point"), hint: t("chart.dimension") },
      { ...Y1, key: "x", label: t("shelf.xAxis") },
      { ...Y1, key: "y2", label: t("shelf.yAxis") },
    ],
  },
  {
    type: "DualAxes",
    label: t("chartType.dual"),
    use: t("chartType.dualNote"),
    slots: [X, { ...Y1, key: "left", label: t("shelf.leftAxis") }, { ...Y1, key: "right", label: t("shelf.rightAxis") }],
  },
  { type: "Funnel", label: t("chartType.funnel"), use: t("chartType.funnelNote"), slots: [{ ...X, label: t("shelf.stage"), hint: t("shelf.stageNote") }, Y1] },
  {
    type: "Radar",
    label: t("chartType.radar"),
    use: t("chartType.radarNote"),
    slots: [{ ...X, label: t("shelf.axes"), hint: t("chart.dimension") }, Y1, { ...COLOR, hint: t("shelf.groupsNote") }],
  },
  {
    type: "Heatmap",
    label: t("chartType.heatmap"),
    use: t("chartType.heatmapNote"),
    slots: [X, { ...X, key: "y", label: t("shelf.yAxis") }, { ...Y1, key: "value", label: t("style.color") }],
  },
  { type: "Kpi", label: t("chart.kpi"), use: t("chartType.kpiNote"), slots: [Y1] },
  {
    type: "Table",
    label: t("chartType.table"),
    use: t("chartType.tableNote"),
    slots: [
      { key: "dims", label: t("chart.rows"), hint: t("shelf.rowsNote"), kind: "dim", min: 0, max: 3 },
      { key: "metrics", label: t("shelf.columns"), hint: t("shelf.columnsNote"), kind: "metric", min: 1, max: 6 },
    ],
  },
];

export const TYPE_INFO = Object.fromEntries(CHART_TYPES.map((t) => [t.type, t])) as Record<
  ChartType,
  ChartTypeInfo
>;

export type SlotValues = Record<string, string[]>;

export function slotsOf(type: ChartType, q: { dims: { field: string }[]; metrics: string[] }): SlotValues {
  const out: SlotValues = {};
  const dims = q.dims.map((d) => d.field);
  const metrics = [...q.metrics];
  for (const s of TYPE_INFO[type].slots) {
    const pool = s.kind === "dim" ? dims : metrics;
    out[s.key] = pool.splice(0, s.max);
  }
  return out;
}

export function refill(type: ChartType, pool: { dims: string[]; metrics: string[] }): SlotValues {
  return slotsOf(type, { dims: pool.dims.map((field) => ({ field })), metrics: pool.metrics });
}

export function queryParts(
  type: ChartType,
  slots: SlotValues,
): { dims: string[]; metrics: string[] } {
  const dims: string[] = [];
  const metrics: string[] = [];
  for (const s of TYPE_INFO[type].slots) {
    (s.kind === "dim" ? dims : metrics).push(...(slots[s.key] ?? []));
  }
  return { dims, metrics };
}

export function missingSlot(type: ChartType, slots: SlotValues): string | null {
  const miss = TYPE_INFO[type].slots.find((s) => (slots[s.key]?.length ?? 0) < s.min);
  return miss ? t("shelf.choose", { label: miss.label }) : null;
}

const OTHER_TEXT = t("chart.other");
const OTHER_COLOR = palette.borderControl;

function hashOf(s: string): number {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h;
}

export function colorScale(values: unknown[]): { domain: string[]; range: string[] } {
  const domain = [...new Set(values.map((v) => String(v)))];
  const used = new Set<number>();
  const color = new Map<string, string>([[OTHER_TEXT, OTHER_COLOR]]);
  for (const v of domain.filter((d) => d !== OTHER_TEXT).sort()) {
    const first = hashOf(v) % CATEGORY.length;
    const order = CATEGORY.map((_, k) => (first + k) % CATEGORY.length);
    const free = order.filter((k) => !used.has(k));
    const i = free.find((k) => ![...used].some((u) => near(k, u))) ?? free[0] ?? first;
    used.add(i);
    color.set(v, CATEGORY[i]!);
  }
  return { domain, range: domain.map((v) => color.get(v)!) };
}

const DAY_S = 86400;
const TICK_STEPS = [60, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, DAY_S, 2 * DAY_S, 3 * DAY_S, 5 * DAY_S, 7 * DAY_S];
const MAX_TICKS = 8;
const MAX_DOTS = 40;

function secondsOf(v: unknown): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})(?::(\d{2}))?$/.exec(String(v));
  return m ? Date.UTC(+m[1]!, +m[2]! - 1, +m[3]!, +m[4]!, +m[5]!, +(m[6] ?? 0)) / 1000 : null;
}

export function timeTicks(values: unknown[]): { shown: Set<unknown>; text: (v: unknown) => string } | null {
  const at = values.map(secondsOf);
  if (at.length < 2 || at.some((s) => s === null)) return null;
  const sec = at as number[];
  const cell = sec[1]! - sec[0]!;
  const span = sec[sec.length - 1]! - sec[0]!;
  const step = TICK_STEPS.find((s) => s % cell === 0 && span / s <= MAX_TICKS) ?? TICK_STEPS[TICK_STEPS.length - 1]!;
  return {
    shown: new Set(values.filter((_, i) => sec[i]! % step === 0)),
    text: (v) => {
      const s = String(v);
      return step >= DAY_S || s.slice(11, 16) === "00:00" ? s.slice(5, 10) : s.slice(11, 16);
    },
  };
}

type Row = Record<string, QueryResult["rows"][number][number]>;

export const EMPTY_TEXT = t("text.empty");

function rowsOf(result: QueryResult): Row[] {
  return result.rows.map((r) =>
    Object.fromEntries(result.columns.map((c, i) => [c.key, r[i] ?? (c.kind === "metric" ? null : EMPTY_TEXT)])),
  );
}

export function byteTicks(min: number, max: number, count: number): number[] {
  const rough = (max - min) / Math.max(1, count);
  if (!(rough > 0)) return [min];
  const unit = 1024 ** Math.max(0, Math.floor(Math.log2(max) / 10));
  const step = unit * ([1 / 8, 1 / 4, 1 / 2, 1, 2, 5, 10, 20, 50, 100, 200, 500].find((n) => n * unit >= rough) ?? 1024);
  const out: number[] = [];
  for (let v = Math.ceil(min / step) * step; v <= max; v += step) out.push(v);
  return out;
}

const STEPS = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000];

export function distinctTicks(label: (v: number) => string) {
  return (min: number, max: number, count: number): number[] => {
    const rough = (max - min) / Math.max(1, count);
    if (!(rough > 0)) return [min];
    const unit = 10 ** Math.floor(Math.log10(rough));
    let out: number[] = [];
    for (const n of STEPS) {
      const step = n * unit;
      if (step < rough) continue;
      const from = Math.ceil(min / step);
      out = Array.from({ length: Math.floor(max / step) - from + 1 }, (_, i) => Number(((from + i) * step).toPrecision(12)));
      if (new Set(out.map(label)).size === out.length) return out;
    }
    return out.slice(0, 1);
  };
}

const WHITE_TEXT_FROM = 0.75;

export function darkCells(values: unknown[]): (v: unknown) => boolean {
  const known = values.filter((v): v is number => typeof v === "number");
  const min = Math.min(...known);
  const span = Math.max(...known) - min;
  return (v) => typeof v === "number" && span > 0 && (v - min) / span > WHITE_TEXT_FROM;
}

function refLine(r: RefLine) {
  return {
    type: "lineY",
    data: [r.value],
    style: { stroke: palette.textSecondary, lineWidth: 1.5, lineDash: [6, 4] },
    labels: [
      {
        text: r.label,
        position: "left",
        style: {
          textAlign: "start",
          textBaseline: "top",
          dx: 4,
          dy: 3,
          fill: palette.textSecondary,
          fillOpacity: 1,
          fontSize: 11,
          background: true,
          backgroundFill: palette.bgBase,
          backgroundOpacity: 0.85,
          backgroundPadding: [0, 2, 0, 2],
        },
      },
    ],
  };
}

export function plotConfig(view: ChartViewSpec, result: QueryResult): Record<string, unknown> | null {
  const type = view.type;
  const cols = result.columns;
  const dims = cols.filter((c) => c.kind !== "metric");
  const metrics = cols.filter((c) => c.kind === "metric");
  const looks = Object.fromEntries(
    metrics.map((m) => [m.key, metricLook(view.metric_props, m.metric, m.label, m.data_type, m.unit)]),
  );
  const fmt = (key: string, short = false) => (v: unknown) =>
    looks[key] ? formatValue(v, looks[key]!.fmt, short) : String(v ?? "");
  const ticks = (key: string) => ({
    tickMethod: looks[key]?.fmt.type === "bytes" ? byteTicks : distinctTicks(fmt(key, true)),
  });
  let data: Row[] = rowsOf(result);
  const legend =
    view.options?.legend === "none" ? false : { color: { position: view.options?.legend ?? "top" } };
  const d0 = dims[0]?.key;
  const d1 = dims[1]?.key;
  const m0 = metrics[0]?.key;
  const m1 = metrics[1]?.key;
  if (!m0 && type !== "Table") return null;
  const tooltip = (key: string) => ({ items: [{ channel: "y", valueFormatter: fmt(key), name: looks[key]?.label }] });

  switch (type) {
    case "Line":
    case "Area":
    case "Column": {
      let colorField = d1;
      let yField = m0!;
      let tip: unknown = d1 ? { items: [{ channel: "y", valueFormatter: fmt(m0!) }] } : tooltip(m0!);
      let axisFmt = fmt(m0!, true);
      if (!d1 && metrics.length > 1) {
        data = data.flatMap((r) =>
          metrics.map((m) => ({ [d0!]: r[d0!] ?? null, series: looks[m.key]!.label, value: r[m.key] ?? null })),
        );
        colorField = "series";
        yField = "value";
        tip = { items: [{ channel: "y", valueFormatter: fmt(m0!) }] };
        axisFmt = fmt(m0!, true);
      }
      const xs = [...new Set(data.map((r) => r[d0!]))];
      const clock = timeTicks(xs);
      const refs = type === "Line" ? (view.options?.refs ?? []) : [];
      return {
        data,
        xField: d0,
        yField,
        ...(colorField ? { colorField } : { style: { fill: CATEGORY[0], stroke: CATEGORY[0] } }),
        scale: {
          ...(colorField ? { color: colorScale(data.map((r) => r[colorField!])) } : {}),
          y: { ...(clock ? { zero: true } : {}), ...ticks(m0!) },
        },
        ...(type !== "Line" && view.options?.stack && colorField ? { stack: true } : {}),
        ...(type === "Column" && !view.options?.stack && colorField ? { group: true } : {}),
        axis: {
          y: { labelFormatter: axisFmt, title: false },
          x: {
            title: false,
            labelAutoRotate: false,
            labelAutoHide: true,
            ...(clock ? { tickFilter: (v: unknown) => clock.shown.has(v), labelFormatter: clock.text } : {}),
          },
        },
        tooltip: tip,
        legend: colorField ? (legend && type === "Line" ? { color: { ...legend.color, itemMarker: "hyphen" } } : legend) : false,
        marginRight: type === "Column" ? 16 : 36,
        ...(type === "Line" && xs.length <= MAX_DOTS ? { point: { sizeField: 2 } } : {}),
        ...(refs.length ? { annotations: refs.map(refLine) } : {}),
      };
    }
    case "Bar":
      return {
        data,
        xField: d0,
        yField: m0,
        style: { fill: CATEGORY[0], maxWidth: 28 },
        scale: { y: ticks(m0!) },
        axis: {
          y: { labelFormatter: fmt(m0!, true), title: false, labelAutoRotate: false, labelAutoHide: true },
          x: { title: false },
        },
        label: { text: m0, formatter: fmt(m0!, true), position: "right", style: { textAlign: "start", dx: 4 } },
        marginRight: 48,
        tooltip: tooltip(m0!),
        legend: false,
      };
    case "Pie": {
      const sorted = [...data].sort((a, b) => Number(b[m0!] ?? 0) - Number(a[m0!] ?? 0));
      if (sorted.length > 6) {
        const rest = sorted.slice(5).reduce((s, r) => s + Number(r[m0!] ?? 0), 0);
        data = [...sorted.slice(0, 5), { [d0!]: OTHER_TEXT, [m0!]: rest }];
      }
      return {
        data,
        angleField: m0,
        colorField: d0,
        innerRadius: 0.6,
        paddingLeft: 56,
        paddingRight: 56,
        scale: { color: colorScale(data.map((r) => r[d0!])) },
        label: { text: (r: Row) => fmt(m0!, true)(r[m0!]), position: "outside" },
        tooltip: { items: [{ channel: "y", valueFormatter: fmt(m0!) }] },
        legend,
      };
    }
    case "Scatter":
      return {
        data,
        xField: m0,
        yField: m1,
        colorField: d0,
        scale: { color: colorScale(data.map((r) => r[d0!])) },
        axis: {
          x: { labelFormatter: fmt(m0!, true), title: looks[m0!]?.label },
          y: { labelFormatter: m1 ? fmt(m1, true) : undefined, title: m1 ? looks[m1]?.label : false },
        },
        legend: false,
        shapeField: "circle",
      };
    case "DualAxes": {
      if (!m1) return null;
      const n0 = looks[m0!]!.label;
      const n1 = looks[m1]!.label;
      const c0 = CATEGORY[0]!;
      const c1 = CATEGORY[2]!;
      return {
        data,
        xField: d0,
        legend,
        axis: { x: { title: false, labelAutoRotate: false, labelAutoHide: true } },
        marginRight: 16,
        scale: { color: { domain: [n0, n1], range: [c0, c1] } },
        children: [
          {
            type: "interval",
            yField: m0,
            colorField: () => n0,
            style: { fill: c0 },
            scale: { y: ticks(m0!) },
            axis: { y: { labelFormatter: fmt(m0!, true), title: n0 } },
            tooltip: { items: [{ channel: "y", valueFormatter: fmt(m0!), name: n0, color: c0 }] },
          },
          {
            type: "line",
            yField: m1,
            colorField: () => n1,
            style: { stroke: c1, lineWidth: 2 },
            scale: { y: ticks(m1) },
            axis: { y: { position: "right", labelFormatter: fmt(m1, true), title: n1 } },
            tooltip: { items: [{ channel: "y", valueFormatter: fmt(m1), name: n1, color: c1 }] },
          },
        ],
      };
    }
    case "Funnel":
      return {
        data,
        xField: d0,
        yField: m0,
        legend: false,
        scale: { color: colorScale(data.map((r) => r[d0!])) },
        label: { text: (r: Row) => `${r[d0!]}  ${fmt(m0!, true)(r[m0!])}` },
        tooltip: tooltip(m0!),
      };
    case "Radar":
      return {
        data,
        xField: d0,
        yField: m0,
        ...(d1 ? { colorField: d1, scale: { color: colorScale(data.map((r) => r[d1])) } } : {}),
        area: { style: { fillOpacity: 0.15 } },
        axis: { y: { labelFormatter: fmt(m0!, true), tickCount: 4, labelFilter: (_: unknown, i: number) => i > 0 } },
        tooltip: tooltip(m0!),
        legend: d1 ? legend : false,
      };
    case "Heatmap": {
      const dark = darkCells(data.map((r) => r[m0!]));
      return {
        data,
        xField: d0,
        yField: d1,
        colorField: m0,
        mark: "cell",
        style: { inset: 0.5 },
        scale: { color: { type: "linear", range: ["#EEF0FF", CATEGORY[0]] } },
        label: {
          text: (r: Row) => fmt(m0!, true)(r[m0!]),
          style: { fontSize: 11, fillOpacity: 1, fill: (r: Row) => (dark(r[m0!]) ? palette.bgBase : palette.text) },
        },
        tooltip: { items: [{ channel: "color", valueFormatter: fmt(m0!) }] },
        legend: false,
        axis: { x: { title: false }, y: { title: false, labelAutoHide: false } },
      };
    }
    default:
      return null;
  }
}

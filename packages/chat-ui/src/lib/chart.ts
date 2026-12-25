import type { ChartSnapshot } from "./events";
import type { ToolCall } from "./run-reducer";

export const CHART_KINDS = [
  "Line",
  "Area",
  "Column",
  "Bar",
  "Pie",
  "Scatter",
  "DualAxes",
  "Funnel",
  "Radar",
  "Heatmap",
] as const;

export type ChartKind = (typeof CHART_KINDS)[number];

const KNOWN_VERSIONS = new Set(["2.6"]);

const KIND_LABEL: Record<ChartKind, string> = {
  Line: "折线图",
  Area: "面积图",
  Column: "柱状图",
  Bar: "条形图",
  Pie: "饼图",
  Scatter: "散点图",
  DualAxes: "双轴图",
  Funnel: "漏斗图",
  Radar: "雷达图",
  Heatmap: "热力图",
};

export function chartOf(call: ToolCall): ChartSnapshot | null {
  const chart = call.artifact?.chart;
  return call.status === "ok" && chart && typeof chart === "object" ? chart : null;
}

export function chartLabel(chart: Pick<ChartSnapshot, "kind">): string {
  return KIND_LABEL[chart.kind as ChartKind] ?? "图表";
}

export function chartTitle(chart: Pick<ChartSnapshot, "kind" | "title">): string {
  return chart.title || chartLabel(chart);
}

export function cannotDraw(chart: ChartSnapshot): string | null {
  if (!CHART_KINDS.includes(chart.kind as ChartKind)) return `不认识的图表类型 ${chart.kind}`;
  if (!KNOWN_VERSIONS.has(chart.catalog_version)) return "这张图的格式这一版界面还不认识";
  if (!Array.isArray(chart.config?.data)) return "这张图没有数据";
  return null;
}

export function chartTable(chart: ChartSnapshot): { columns: string[]; rows: Record<string, unknown>[] } {
  const rows = Array.isArray(chart.config?.data) ? chart.config.data : [];
  const columns = chart.columns?.length ? chart.columns.map((c) => c.name) : Object.keys(rows[0] ?? {});
  return { columns, rows };
}

function cell(v: unknown): string {
  if (v === null || v === undefined) return "";
  return String(v).replace(/[\t\n\r]+/g, " ");
}

export function chartTsv(chart: ChartSnapshot): string {
  const { columns, rows } = chartTable(chart);
  return [columns.join("\t"), ...rows.map((r) => columns.map((c) => cell(r[c])).join("\t"))].join("\n");
}

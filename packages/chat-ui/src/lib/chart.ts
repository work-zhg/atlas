/**
 * 图表卡片的决定（c4-model/agent/chart/code-chart-card.html）：哪次调用出卡片、能不能画、数据表长什么样。
 * 只做决定、不画：网页的 ChartCard 与手机 App 共用。
 */
import type { ChartSnapshot } from "./events";
import type { ToolCall } from "./run-reducer";

/** 第一期的 10 种图（和后端目录同名）。不在里面的不交给图表库 */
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

/** 认识的目录版本：后端升级改了写法，老会话里的图带着当时的版本，不认识就切数据表 */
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

/**
 * ChartTimeline 的规则：这次调用画成了一张图就单独成一项。
 * 退回的调用没有图表，照常留在步骤里（「画图（没成功）」）。
 */
export function chartOf(call: ToolCall): ChartSnapshot | null {
  const chart = call.artifact?.chart;
  return call.status === "ok" && chart && typeof chart === "object" ? chart : null;
}

export function chartLabel(chart: Pick<ChartSnapshot, "kind">): string {
  return KIND_LABEL[chart.kind as ChartKind] ?? "图表";
}

/** 卡片标题：没写标题就用图表类型 */
export function chartTitle(chart: Pick<ChartSnapshot, "kind" | "title">): string {
  return chart.title || chartLabel(chart);
}

/**
 * RenderGuard：前端再挡一层。后端检查过，这里防的是老会话里的旧版本和被篡改的事件。
 * 返回不能画的原因；能画返回 null。
 */
export function cannotDraw(chart: ChartSnapshot): string | null {
  if (!CHART_KINDS.includes(chart.kind as ChartKind)) return `不认识的图表类型 ${chart.kind}`;
  if (!KNOWN_VERSIONS.has(chart.catalog_version)) return "这张图的格式这一版界面还不认识";
  if (!Array.isArray(chart.config?.data)) return "这张图没有数据";
  return null;
}

/** 数据表：列来自快照，行来自配置里的 data */
export function chartTable(chart: ChartSnapshot): { columns: string[]; rows: Record<string, unknown>[] } {
  const rows = Array.isArray(chart.config?.data) ? chart.config.data : [];
  const columns = chart.columns?.length ? chart.columns.map((c) => c.name) : Object.keys(rows[0] ?? {});
  return { columns, rows };
}

function cell(v: unknown): string {
  if (v === null || v === undefined) return "";
  return String(v).replace(/[\t\n\r]+/g, " ");
}

/** 「复制表格」：制表符分隔，能直接贴进表格软件 */
export function chartTsv(chart: ChartSnapshot): string {
  const { columns, rows } = chartTable(chart);
  return [columns.join("\t"), ...rows.map((r) => columns.map((c) => cell(r[c])).join("\t"))].join("\n");
}

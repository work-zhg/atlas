/**
 * 12 种形式（概要设计 §6）：10 种统计图和 Atlas 智能体的图表工具（render_chart）同名、同一种「哪个字段画在
 * 哪」的叫法，另加指标卡和表格。每种形式有几个「位置」，编辑器把维度、指标放进去；取数定义里的维度、指标
 * 就按位置的先后排（不另存位置）。
 */
import { palette } from "@atlas/ui";

import { formatValue, metricLook } from "./format";
import type { ChartType, ChartViewSpec, QueryResult } from "./types";

/**
 * 图表配色：主色打头，相邻两色色相拉开。和 Atlas 对话里的图表卡片同一组颜色，只是把绿色挪到第 6 位
 * （原来绿 #10B981 和粉 #EC4899 相邻，红绿色弱分不开）。颜色跟着取值走：同一个取值在所有图里同一个颜色。
 */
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

const X: Slot = { key: "x", label: "横轴", hint: "维度 · 通常放时间", kind: "dim", min: 1, max: 1 };
const Y4: Slot = { key: "y", label: "纵轴", hint: "数值，最多 4 个", kind: "metric", min: 1, max: 4 };
const Y1: Slot = { key: "y", label: "数值", hint: "数值", kind: "metric", min: 1, max: 1 };
const COLOR: Slot = {
  key: "color",
  label: "分色",
  hint: "维度 · 按维度拆成多条（只放一个指标时）",
  kind: "dim",
  min: 0,
  max: 1,
};

export const CHART_TYPES: ChartTypeInfo[] = [
  { type: "Line", label: "折线图", use: "随时间的变化", slots: [X, Y4, COLOR] },
  { type: "Area", label: "面积图", use: "随时间的变化，可以堆叠看总量", slots: [X, Y4, COLOR] },
  { type: "Column", label: "柱状图", use: "比较几个分类；可分组、可堆叠", slots: [X, Y4, COLOR] },
  { type: "Bar", label: "条形图", use: "分类多、名字长时排行", slots: [{ ...X, label: "分类", hint: "维度" }, Y1] },
  { type: "Pie", label: "饼图", use: "占比；超过 6 块的并成「其他」", slots: [{ ...X, label: "分类", hint: "维度" }, { ...Y1, label: "大小" }] },
  {
    type: "Scatter",
    label: "散点图",
    use: "两个指标之间的关系",
    slots: [
      { ...X, key: "point", label: "每个点", hint: "维度" },
      { ...Y1, key: "x", label: "横轴" },
      { ...Y1, key: "y2", label: "纵轴" },
    ],
  },
  {
    type: "DualAxes",
    label: "双轴图",
    use: "柱 + 线，两个刻度",
    slots: [X, { ...Y1, key: "left", label: "左轴（柱）" }, { ...Y1, key: "right", label: "右轴（线）" }],
  },
  { type: "Funnel", label: "漏斗图", use: "有先后的阶段转化", slots: [{ ...X, label: "阶段", hint: "维度（先后在数据集里定）" }, Y1] },
  {
    type: "Radar",
    label: "雷达图",
    use: "几个方面的对比",
    slots: [{ ...X, label: "各个轴", hint: "维度" }, Y1, { ...COLOR, hint: "维度 · 最多 3 组" }],
  },
  {
    type: "Heatmap",
    label: "热力图",
    use: "两个维度交叉的强弱",
    slots: [X, { ...X, key: "y", label: "纵轴" }, { ...Y1, key: "value", label: "颜色深浅" }],
  },
  { type: "Kpi", label: "指标卡", use: "一个关键数字", slots: [Y1] },
  {
    type: "Table",
    label: "表格",
    use: "看明细数字",
    slots: [
      { key: "dims", label: "行", hint: "维度，0–3 个", kind: "dim", min: 0, max: 3 },
      { key: "metrics", label: "列", hint: "数值，1–6 个", kind: "metric", min: 1, max: 6 },
    ],
  },
];

export const TYPE_INFO = Object.fromEntries(CHART_TYPES.map((t) => [t.type, t])) as Record<
  ChartType,
  ChartTypeInfo
>;

/** 位置 → 放了什么（维度是字段编码，指标是 metric_uuid）。按位置先后从取数定义里分出来 */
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

/** 换形式时放不下的先收着（pool），换回来时自动放回去 */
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

/** 少放了什么：→ 一句话；齐了 → null */
export function missingSlot(type: ChartType, slots: SlotValues): string | null {
  const miss = TYPE_INFO[type].slots.find((s) => (slots[s.key]?.length ?? 0) < s.min);
  return miss ? `还没放「${miss.label}」` : null;
}

// ── 结果 → 图表库的配置

/** 饼图里并起来的那一块：不占分类颜色，用中性的浅灰 */
const OTHER_TEXT = "其他";
const OTHER_COLOR = palette.borderControl;

function hashOf(s: string): number {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h;
}

/**
 * 颜色跟着取值走：同样这几个取值，在哪张图里、排第几都是同样的颜色。两个取值算到同一个颜色时，
 * 后一个（按名字排）往后挪到没人用的，10 个以内不重复。
 */
export function colorScale(values: unknown[]): { domain: string[]; range: string[] } {
  const domain = [...new Set(values.map((v) => String(v)))];
  const used = new Set<number>();
  const color = new Map<string, string>([[OTHER_TEXT, OTHER_COLOR]]);
  for (const v of domain.filter((d) => d !== OTHER_TEXT).sort()) {
    let i = hashOf(v) % CATEGORY.length;
    if (used.size < CATEGORY.length) while (used.has(i)) i = (i + 1) % CATEGORY.length;
    used.add(i);
    color.set(v, CATEGORY[i]!);
  }
  return { domain, range: domain.map((v) => color.get(v)!) };
}

type Row = Record<string, QueryResult["rows"][number][number]>;

/** 维度没有值的那一组也要有个名字，不然图上写的是 null */
export const EMPTY_TEXT = "（空）";

function rowsOf(result: QueryResult): Row[] {
  return result.rows.map((r) =>
    Object.fromEntries(result.columns.map((c, i) => [c.key, r[i] ?? (c.kind === "metric" ? null : EMPTY_TEXT)])),
  );
}

/**
 * 配置的写法和 render_chart 一样（xField / yField / colorField / angleField、children），
 * 交给 @ant-design/plots。数值格式按这张图里每个指标的显示名和格式。
 */
export function plotConfig(view: ChartViewSpec, result: QueryResult): Record<string, unknown> | null {
  const type = view.type;
  const cols = result.columns;
  const dims = cols.filter((c) => c.kind !== "metric");
  const metrics = cols.filter((c) => c.kind === "metric");
  const looks = Object.fromEntries(
    metrics.map((m) => [m.key, metricLook(view.metric_props, m.metric, m.label, m.data_type)]),
  );
  const fmt = (key: string, short = false) => (v: unknown) =>
    looks[key] ? formatValue(v, looks[key]!.fmt, short) : String(v ?? "");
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
        // 几个指标画在一起：拆成「系列」（显示名），共用一个刻度
        data = data.flatMap((r) =>
          metrics.map((m) => ({ [d0!]: r[d0!] ?? null, series: looks[m.key]!.label, value: r[m.key] ?? null })),
        );
        colorField = "series";
        yField = "value";
        tip = { items: [{ channel: "y", valueFormatter: fmt(m0!) }] };
        axisFmt = fmt(m0!, true);
      }
      return {
        data,
        xField: d0,
        yField,
        ...(colorField
          ? { colorField, scale: { color: colorScale(data.map((r) => r[colorField!])) } }
          : { style: { fill: CATEGORY[0], stroke: CATEGORY[0] } }),
        ...(type !== "Line" && view.options?.stack && colorField ? { stack: true } : {}),
        ...(type === "Column" && !view.options?.stack && colorField ? { group: true } : {}),
        // 横轴标签不竖起来：放不下就隔几个隐藏
        axis: { y: { labelFormatter: axisFmt, title: false }, x: { title: false, labelAutoRotate: false, labelAutoHide: true } },
        tooltip: tip,
        legend: colorField ? legend : false,
        // 折线、面积的最后一个点贴着右边，日期要多留半个标签的位置
        marginRight: type === "Column" ? 16 : 36,
        ...(type === "Line" ? { point: { sizeField: 2 } } : {}),
      };
    }
    case "Bar":
      return {
        data,
        xField: d0,
        yField: m0,
        style: { fill: CATEGORY[0] },
        axis: {
          y: { labelFormatter: fmt(m0!, true), title: false, labelAutoRotate: false, labelAutoHide: true },
          x: { title: false },
        },
        // 数字写在条的外面：条短的时候写在里面会压住分类名
        label: { text: m0, formatter: fmt(m0!, true), position: "right", style: { textAlign: "start", dx: 4 } },
        marginRight: 48,
        tooltip: tooltip(m0!),
        legend: false,
      };
    case "Pie": {
      // 超过 6 块的并成「其他」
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
        // 外侧标签留出位置，不被卡片边裁掉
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
      // 两组图形的颜色直接写在样式里。图例项和柱子的提示名取的是颜色值：让它就是显示名，再用顶层的
      // 颜色比例尺把这两个名字对上同样的颜色；线的提示名认 name，两处都写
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
            axis: { y: { labelFormatter: fmt(m0!, true), title: n0 } },
            tooltip: { items: [{ channel: "y", valueFormatter: fmt(m0!), name: n0, color: c0 }] },
          },
          {
            type: "line",
            yField: m1,
            colorField: () => n1,
            style: { stroke: c1, lineWidth: 2 },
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
      const top = Math.max(...data.map((r) => Number(r[m0!] ?? 0)));
      return {
        data,
        xField: d0,
        yField: d1,
        colorField: m0,
        mark: "cell",
        style: { inset: 0.5 },
        // ★ type 要写明：不写时图表库会把数值当分类，每个数一种颜色，深浅就不代表大小了
        scale: { color: { type: "linear", range: ["#EEF0FF", CATEGORY[0]] } },
        label: {
          text: (r: Row) => fmt(m0!, true)(r[m0!]),
          style: { fontSize: 11, fillOpacity: 1, fill: (r: Row) => (Number(r[m0!] ?? 0) > top / 2 ? palette.bgBase : palette.text) },
        },
        tooltip: { items: [{ channel: "color", valueFormatter: fmt(m0!) }] },
        // 每一格都写着数，不用再放一条色带图例
        legend: false,
        axis: { x: { title: false }, y: { title: false, labelAutoHide: false } },
      };
    }
    default:
      return null;
  }
}

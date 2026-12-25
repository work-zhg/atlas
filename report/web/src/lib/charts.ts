/**
 * 12 种形式（概要设计 §6）：10 种统计图和 Atlas 智能体的图表工具（render_chart）同名、同一种「哪个字段画在
 * 哪」的叫法，另加指标卡和表格。每种形式有几个「位置」，编辑器把维度、指标放进去；取数定义里的维度、指标
 * 就按位置的先后排（不另存位置）。
 */
import { palette } from "@atlas/ui";

import { formatValue, metricLook } from "./format";
import type { ChartType, ChartViewSpec, QueryResult, RefLine } from "./types";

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

/** 色觉正常也容易看混的几对（OKLab 色差不到 15）：同一张图里尽量不一起用。写的是上面的下标 */
const NEAR: [number, number][] = [
  [5, 7], // 绿、青绿
  [2, 8], // 琥珀、橙
  [6, 8], // 红、橙
  [0, 4], // 靛、紫
  [3, 6], // 粉、红
  [1, 7], // 天蓝、青绿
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
 * 颜色跟着取值走：同样这几个取值，在哪张图里、排第几都是同样的颜色。两个取值算到同一个颜色、或者
 * 容易看混的颜色时，后一个（按名字排）往后挪；挪不开就只求不重复，10 个以内不会一样。
 */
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
/** 时间轴上隔多久写一个字（秒） */
const TICK_STEPS = [60, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, DAY_S, 2 * DAY_S, 3 * DAY_S, 5 * DAY_S, 7 * DAY_S];
/** 时间轴上最多写几个 */
const MAX_TICKS = 8;
/** 横轴上多于这么多个点就不画圆点了：连成一片，反而看不清线 */
const MAX_DOTS = 40;

/** 2026-12-25 09:30(:30) → 秒（只用来算间隔，不管时区）；不是带钟点的时间 → null */
function secondsOf(v: unknown): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})(?::(\d{2}))?$/.exec(String(v));
  return m ? Date.UTC(+m[1]!, +m[2]! - 1, +m[3]!, +m[4]!, +m[5]!, +(m[6] ?? 0)) / 1000 : null;
}

/**
 * 带钟点的时间轴写哪几个：落在整点、整天上的，最多 8 个。同一天里写钟点，跨天的那一格写日期。
 * 不是带钟点的（按日、按月的）→ null，照原样写。
 */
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

/** 维度没有值的那一组也要有个名字，不然图上写的是 null */
export const EMPTY_TEXT = "（空）";

function rowsOf(result: QueryResult): Row[] {
  return result.rows.map((r) =>
    Object.fromEntries(result.columns.map((c, i) => [c.key, r[i] ?? (c.kind === "metric" ? null : EMPTY_TEXT)])),
  );
}

/** 容量的刻度按 1024 进位取整：0、5 GB、10 GB，或者 0、512 MB、1 GB；不是 4.7 GB、9.3 GB */
export function byteTicks(min: number, max: number, count: number): number[] {
  const rough = (max - min) / Math.max(1, count);
  if (!(rough > 0)) return [min];
  const unit = 1024 ** Math.max(0, Math.floor(Math.log2(max) / 10));
  const step = unit * ([1 / 8, 1 / 4, 1 / 2, 1, 2, 5, 10, 20, 50, 100, 200, 500].find((n) => n * unit >= rough) ?? 1024);
  const out: number[] = [];
  for (let v = Math.ceil(min / step) * step; v <= max; v += step) out.push(v);
  return out;
}

/** 参考线用文字的颜色画虚线：它不是哪一组数据，不占分类颜色 */
function refLine(r: RefLine) {
  return {
    type: "lineY",
    data: [r.value],
    style: { stroke: palette.textSecondary, lineWidth: 1.5, lineDash: [6, 4] },
    labels: [
      // 写在左下、垫上底色：右边是最新的数；数过了线就在线的上面，那时最要看清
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
          // 监控的线从 0 起画：看的是高不高、离上限多远，不把一点点波动放大
          ...(clock ? { y: { zero: true, ...(looks[m0!]!.fmt.type === "bytes" ? { tickMethod: byteTicks } : {}) } } : {}),
        },
        ...(type !== "Line" && view.options?.stack && colorField ? { stack: true } : {}),
        ...(type === "Column" && !view.options?.stack && colorField ? { group: true } : {}),
        // 横轴标签不竖起来：放不下就隔几个隐藏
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
        // 图例的标记写明是横线：有参考线时图表库会拿参考线的样子当标记
        legend: colorField ? (legend && type === "Line" ? { color: { ...legend.color, itemMarker: "hyphen" } } : legend) : false,
        // 折线、面积的最后一个点贴着右边，日期要多留半个标签的位置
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
        // 只剩一两个分类时也不画成一大块
        style: { fill: CATEGORY[0], maxWidth: 28 },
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

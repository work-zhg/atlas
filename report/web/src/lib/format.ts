/**
 * 数值格式（概要设计 §4.3、§6）：数据集只说指标是什么数（整数 / 小数 / 百分比），怎么显示在图表里定。
 *
 *   整数     60,340
 *   小数     过万用万、过亿用亿：3.58 亿、7,037 万、5,931
 *   百分比   存的是 0.29 这样的小数 → 29.2%
 *   容量     存的是字节数，按 1024 进位：201326592 → 192 MB
 *
 * short = 坐标轴刻度、图上的数字：小数最多 1 位，大数自动换成万 / 亿（整数换了单位也留 1 位：1.2 亿、
 * 1 亿，都取整的话相邻刻度会变成同一个数）。不到 1 的按大小多留几位（0.02、0.04），也是同一个道理。
 */
import type { DataType, MetricProps, NumberFormat } from "./types";

export const UNIT_TEXT: [NonNullable<NumberFormat["unit"]>, string][] = [
  ["none", "无"],
  ["auto", "自动（万 / 亿）"],
  ["k", "千"],
  ["w", "万"],
  ["yi", "亿"],
];
const UNIT_DIV: Record<string, [number, string]> = { k: [1e3, "千"], w: [1e4, "万"], yi: [1e8, "亿"] };

const BYTE_UNITS = ["B", "KB", "MB", "GB", "TB"];

export const TYPE_TEXT: Record<DataType, string> = { integer: "整数", decimal: "小数", percent: "百分比", bytes: "容量" };

export function typeFormat(t: DataType | null | undefined): NumberFormat {
  if (t === "integer") return { type: "number", unit: "none", dec: 0, sep: true };
  if (t === "percent") return { type: "percent", dec: 1 };
  if (t === "bytes") return { type: "bytes", dec: 1 };
  return { type: "number", unit: "auto", dec: 2, sep: true };
}

function numStr(x: number, dec: number, sep: boolean, trim: boolean): string {
  let s = x.toFixed(dec);
  if (trim && s.includes(".")) s = s.replace(/\.?0+$/, "");
  if (!sep) return s;
  const [i, d] = s.split(".");
  return i!.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (d ? `.${d}` : "");
}

export function formatValue(v: unknown, f: NumberFormat, short = false): string {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" ? Number(v) : NaN;
  if (!Number.isFinite(n)) return "—";
  const pre = f.prefix ?? "";
  const suf = f.suffix ?? "";
  let dec = Math.max(0, Math.min(4, f.dec ?? 2));
  if (f.type === "percent") return `${pre}${numStr(n * 100, short ? Math.min(dec, 1) : dec, false, short)}%${suf}`;
  const a = Math.abs(n);
  if (f.type === "bytes") {
    let i = a < 1 ? 0 : Math.min(BYTE_UNITS.length - 1, Math.floor(Math.log2(a) / 10));
    // 差一点到 1 GB 的，四舍五入后是 1024 MB：写成 1 GB
    if (i < BYTE_UNITS.length - 1 && Number((a / 1024 ** i).toFixed(i ? dec : 0)) >= 1024) i += 1;
    const x = n / 1024 ** i;
    // 刻度隔 256 MB 时会有 1.25 GB，只留 1 位就不准了
    if (short) dec = Math.abs(x) < 10 ? 2 : Math.min(dec, 1);
    return `${pre}${numStr(x, i ? dec : 0, false, true)} ${BYTE_UNITS[i]}${suf}`;
  }
  let u = f.unit ?? "none";
  if (u === "auto" || (short && u === "none" && a >= 1e4)) u = a >= 1e8 ? "yi" : a >= 1e4 ? "w" : "none";
  const ud = UNIT_DIV[u];
  const x = ud ? n / ud[0] : n;
  // 自动单位：大数少留小数（7,037 万、5,931、3.58 亿）
  if (f.unit === "auto") {
    // 很小的多留一位：0.004 不写成 0.00
    dec = Math.abs(x) >= 1000 ? 0 : Math.abs(x) >= 100 ? Math.min(dec, 1) : a > 0 && a < 0.1 ? Math.max(dec, 3) : dec;
  }
  if (short) {
    if (a > 0 && a < 1 && dec > 0) dec = Math.min(4, Math.ceil(-Math.log10(a)) + 1);
    else dec = ud && Math.abs(x) < 1000 ? 1 : Math.min(dec, 1);
  }
  return `${pre}${numStr(x, dec, f.sep !== false, short)}${ud ? ` ${ud[1]}` : ""}${suf}`;
}

/** 这张图里一个指标的显示名和格式 */
export function metricLook(
  props: Record<string, MetricProps> | undefined,
  metric: string | null,
  label: string,
  dataType: DataType | null,
): { label: string; fmt: NumberFormat } {
  const p = (metric && props?.[metric]) || {};
  return { label: p.label || label, fmt: p.fmt ?? typeFormat(dataType) };
}

export function describeFormat(f: NumberFormat): string {
  const ps = f.prefix || f.suffix ? `前后缀「${f.prefix ?? ""}…${f.suffix ?? ""}」` : "";
  if (f.type !== "number")
    return [f.type === "percent" ? "百分比" : "容量", `${f.dec ?? 1} 位小数`, ps].filter(Boolean).join(" · ");
  const unit = f.unit && f.unit !== "none" ? `单位：${UNIT_TEXT.find((u) => u[0] === f.unit)?.[1]}` : "";
  return ["数字", unit, `${f.dec ?? 2} 位小数`, f.sep !== false ? "千分位" : "", ps].filter(Boolean).join(" · ");
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (x: number) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function clock(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** 列表、标题下的时间：刚刚、3 分钟前、2 小时前、昨天、5 天前，再早显示日期 */
export function relTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return "刚刚";
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`;
  if (s < 86400) return `${Math.floor(s / 3600)} 小时前`;
  if (s < 2 * 86400) return "昨天";
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} 天前`;
  const pad = (x: number) => String(x).padStart(2, "0");
  const ymd = `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  return d.getFullYear() === new Date().getFullYear() ? ymd : `${d.getFullYear()}-${ymd}`;
}

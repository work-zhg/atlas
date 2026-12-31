import { isChinese } from "@atlas/web-core";

import { t } from "../i18n";
import type { DataType, MetricProps, NumberFormat } from "./types";

export const UNIT_TEXT: [NonNullable<NumberFormat["unit"]>, string][] = [
  ["none", t("common.none")],
  ["auto", t("unit.auto")],
  ["k", t("unit.thousand")],
  ["w", t("unit.tenThousand")],
  ["yi", t("unit.hundredMillion")],
];
type Scale = [number, string];
const SCALES: { unit: Record<string, Scale>; auto: Scale[] } = isChinese()
  ? {
      unit: { k: [1e3, t("scale.thousand")], w: [1e4, t("scale.tenThousand")], yi: [1e8, t("scale.hundredMillion")] },
      auto: [
        [1e8, t("scale.hundredMillion")],
        [1e4, t("scale.tenThousand")],
      ],
    }
  : {
      unit: { k: [1e3, "K"], w: [1e3, "K"], yi: [1e6, "M"] },
      auto: [
        [1e9, "B"],
        [1e6, "M"],
        [1e3, "K"],
      ],
    };
const SHORTEN_FROM = 1e4;

const BYTE_UNITS = ["B", "KB", "MB", "GB", "TB"];

export const TYPE_TEXT: Record<DataType, string> = { integer: t("dataType.integer"), decimal: t("dataType.decimal"), percent: t("format.percent"), bytes: t("format.bytes") };

export function typeFormat(t: DataType | null | undefined, unit = ""): NumberFormat {
  if (t === "percent") return { type: "percent", dec: 1 };
  if (t === "bytes") return { type: "bytes", dec: 1 };
  const said = unit.trim();
  const shown: NumberFormat = t === "integer" ? { type: "number", unit: "none", dec: 0, sep: true } : { type: "number", unit: "auto", dec: 2, sep: true };
  return said ? { ...shown, suffix: said === "%" ? said : ` ${said}` } : shown;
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
    if (i < BYTE_UNITS.length - 1 && Number((a / 1024 ** i).toFixed(i ? dec : 0)) >= 1024) i += 1;
    const x = n / 1024 ** i;
    if (short) dec = Math.abs(x) < 10 ? 2 : Math.min(dec, 1);
    return `${pre}${numStr(x, i ? dec : 0, false, true)} ${BYTE_UNITS[i]}${suf}`;
  }
  const u = f.unit ?? "none";
  const auto = u === "auto" || (short && u === "none");
  const ud = auto ? SCALES.auto.find(([from]) => a >= Math.max(from, SHORTEN_FROM)) : SCALES.unit[u];
  const x = ud ? n / ud[0] : n;
  if (f.unit === "auto") {
    dec = Math.abs(x) >= 1000 ? 0 : Math.abs(x) >= 100 ? Math.min(dec, 1) : a > 0 && a < 0.1 ? Math.max(dec, 3) : dec;
  }
  if (short) {
    if (a > 0 && a < 1 && dec > 0) dec = Math.min(4, Math.ceil(-Math.log10(a)) + 1);
    else dec = ud && Math.abs(x) < 1000 ? 1 : Math.min(dec, 1);
  }
  const scale = ud ? (isChinese() ? ` ${ud[1]}` : ud[1]) : "";
  return `${pre}${numStr(x, dec, f.sep !== false, short)}${scale}${scale && isChinese() ? suf.trimStart() : suf}`;
}

export function metricLook(
  props: Record<string, MetricProps> | undefined,
  metric: string | null,
  label: string,
  dataType: DataType | null,
  unit = "",
): { label: string; fmt: NumberFormat } {
  const p = (metric && props?.[metric]) || {};
  return { label: p.label || label, fmt: p.fmt ?? typeFormat(dataType, unit) };
}

export function describeFormat(f: NumberFormat): string {
  const ps = f.prefix || f.suffix ? t("format.describeAffixes", { prefix: f.prefix ?? "", suffix: f.suffix ?? "" }) : "";
  if (f.type !== "number")
    return [f.type === "percent" ? t("format.percent") : t("format.bytes"), t("format.describeDecimals", { count: f.dec ?? 1 }), ps].filter(Boolean).join(" · ");
  const unit = f.unit && f.unit !== "none" ? t("format.describeUnit", { unit: UNIT_TEXT.find((u) => u[0] === f.unit)?.[1] }) : "";
  return [t("format.number"), unit, t("format.describeDecimals", { count: f.dec ?? 2 }), f.sep !== false ? t("format.thousands") : "", ps].filter(Boolean).join(" · ");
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

export function relTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return t("common.justNow");
  if (s < 3600) return t("time.minutesAgo", { count: Math.floor(s / 60) });
  if (s < 86400) return t("time.hoursAgo", { count: Math.floor(s / 3600) });
  if (s < 2 * 86400) return t("common.yesterday");
  if (s < 7 * 86400) return t("time.daysAgo", { count: Math.floor(s / 86400) });
  const pad = (x: number) => String(x).padStart(2, "0");
  const ymd = `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  return d.getFullYear() === new Date().getFullYear() ? ymd : `${d.getFullYear()}-${ymd}`;
}

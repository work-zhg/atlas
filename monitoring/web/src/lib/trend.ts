import type { PointOut, Span, ThresholdOut } from "@atlas/api-types/monitoring";

import { monthDay } from "./format";

export interface Slot {
  day: string;
  label: string;
  now: number | null;
  before: number | null;
}

export interface Axis {
  low: number;
  high: number;
  ticks: number[];
}

const STEPS = [0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10];
const LINES = 5;
const HEADROOM = 1.08;

export function axis(values: number[]): Axis {
  const most = Math.max(0, ...values) * HEADROOM;
  const least = Math.min(0, ...values) * HEADROOM;
  const range = most - least || 1;
  const size = 10 ** Math.floor(Math.log10(range));
  const step = STEPS.map((k) => k * size).find((s) => range / s <= LINES) ?? range;
  const from = Math.floor(least / step);
  const to = Math.max(Math.ceil(most / step), from + 1);
  const ticks = Array.from({ length: to - from + 1 }, (_, i) => Number(((from + i) * step).toPrecision(12)));
  return { low: ticks[0]!, high: ticks.at(-1)!, ticks };
}

const dayOfMonth = (day: string) => Number(day.slice(8, 10));

const lengthOfMonth = (day: string) => new Date(Date.UTC(Number(day.slice(0, 4)), Number(day.slice(5, 7)), 0)).getUTCDate();

export function slots(span: Span, current: PointOut[], previous: PointOut[]): Slot[] {
  if (span === "day") return current.map((p) => ({ day: p.day, label: monthDay(p.day), now: p.value, before: null }));
  const [first] = current;
  if (!first) return [];
  const now = new Map(current.map((p) => [dayOfMonth(p.day), p.value]));
  const before = new Map(previous.map((p) => [dayOfMonth(p.day), p.value]));
  const days = Math.max(lengthOfMonth(first.day), ...before.keys());
  return Array.from({ length: days }, (_, i) => ({
    day: `${first.day.slice(0, 8)}${String(i + 1).padStart(2, "0")}`,
    label: String(i + 1),
    now: now.get(i + 1) ?? null,
    before: before.get(i + 1) ?? null,
  }));
}

export function labelled(span: Span, count: number, narrow: boolean): number[] {
  const every = narrow ? 10 : 5;
  const all = Array.from({ length: count }, (_, i) => i);
  if (span === "month") return all.filter((i) => i === 0 || (i + 1) % every === 0);
  return all.filter((i) => (count - 1 - i) % every === 0);
}

export const reached = (limit: Pick<ThresholdOut, "op" | "value">, value: number | null) =>
  value !== null && (limit.op === "above" ? value > limit.value : value < limit.value);

export const lastOf = (values: (number | null)[]) => values.reduce<number>((last, v, i) => (v === null ? last : i), -1);

export function line(values: (number | null)[], x: (i: number) => number, y: (v: number) => number): string {
  let drawing = false;
  return values
    .map((v, i) => {
      if (v === null) {
        drawing = false;
        return "";
      }
      const to = `${drawing ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      drawing = true;
      return to;
    })
    .join("");
}

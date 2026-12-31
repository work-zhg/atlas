import type { TrendPointOut } from "@atlas/api-types/monitoring";

export interface Point {
  at: number;
  value: number;
}

export interface Axis {
  low: number;
  high: number;
  ticks: number[];
}

export interface TimeTick {
  at: number;
  label: string;
}

const STEPS = [0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10];
const LINES = 5;
const HEADROOM = 1.08;

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const TIME_STEPS = [HOUR / 4, HOUR / 2, HOUR, 2 * HOUR, 3 * HOUR, 6 * HOUR, 12 * HOUR, DAY, 2 * DAY, 5 * DAY, 10 * DAY, 30 * DAY];
const GAP = 1.5;

export const pointsOf = (points: TrendPointOut[]): Point[] => points.map((p) => ({ at: Date.parse(p.at), value: p.value }));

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

const two = (n: number) => String(n).padStart(2, "0");

export function moment(at: number): string {
  const d = new Date(at);
  return `${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`;
}

export function timeTicks(from: number, to: number, most: number): TimeTick[] {
  const step = TIME_STEPS.find((s) => (to - from) / s <= most) ?? Math.ceil((to - from) / most / DAY) * DAY;
  const start = new Date(from);
  start.setHours(0, 0, 0, 0);
  const found: TimeTick[] = [];
  for (let at = start.getTime(); at <= to; at += step) {
    if (at < from) continue;
    const said = moment(at);
    found.push({ at, label: step >= DAY || said.endsWith("00:00") ? said.slice(0, 5) : said.slice(6) });
  }
  return found;
}

export function line(points: Point[], x: (at: number) => number, y: (value: number) => number, everyMs?: number): string {
  return points
    .map((p, i) => {
      const before = points[i - 1];
      const joined = before && !(everyMs && p.at - before.at > everyMs * GAP);
      return `${joined ? "L" : "M"}${x(p.at).toFixed(1)},${y(p.value).toFixed(1)}`;
    })
    .join("");
}

export function nearest(points: Point[], at: number): number {
  let found = 0;
  points.forEach((p, i) => {
    if (Math.abs(p.at - at) < Math.abs(points[found]!.at - at)) found = i;
  });
  return found;
}

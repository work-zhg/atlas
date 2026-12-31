"use client";

import type { Engine, TrendOut } from "@atlas/api-types/monitoring";
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { t } from "@/i18n";
import { amount } from "@/lib/format";
import { axis, line, moment, nearest, pointsOf, timeTicks, type Point } from "@/lib/trend";

import styles from "./biz.module.css";
import { LEVEL } from "./tags";

const TOP = 14;
const FOOT = 24;
const RIGHT = 10;
const INSET = 6;
const PER_CHAR = 6.8;
const LABEL = 16;
const PER_TICK = 72;
const PROMETHEUS_STEP_MS = 900_000;
const COLOR = { critical: "#dc2626", warning: "#b45309" } as const;
const LINE = "var(--primary)";

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const seen = new ResizeObserver(([entry]) => setWidth(Math.floor(entry?.contentRect.width ?? 0)));
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return [ref, width] as const;
}

export function TrendChart({ trend, engine, height = 220 }: { trend: TrendOut; engine: Engine; height?: number }) {
  const [box, width] = useWidth();
  const points = pointsOf(trend.points);
  const last = points.at(-1);
  return (
    <>
      <div className={styles.legend}>
        <span>
          <i aria-hidden /> {trend.title} {last && <b>{amount(last.value, trend.unit)}</b>}
        </span>
      </div>
      <div ref={box} className={styles.chart} style={{ height }}>
        {width > 0 && points.length > 0 && <Plot trend={trend} points={points} every={engine === "promql" ? PROMETHEUS_STEP_MS : undefined} width={width} height={height} />}
      </div>
    </>
  );
}

function Plot({ trend, points, every, width, height }: { trend: TrendOut; points: Point[]; every: number | undefined; width: number; height: number }) {
  const [chosen, setChosen] = useState<number | null>(null);
  const { low, high, ticks } = axis([...points.map((p) => p.value), ...trend.thresholds.map((l) => l.value)]);
  const from = points[0]!.at;
  const to = points.at(-1)!.at;
  const left = 12 + Math.max(...ticks.map((v) => amount(v).length)) * PER_CHAR;
  const right = width - RIGHT;
  const foot = height - FOOT;
  const x = (at: number) => (to === from ? (left + right) / 2 : left + INSET + ((at - from) / (to - from)) * (right - left - 2 * INSET));
  const y = (value: number) => foot - ((value - low) / (high - low)) * (foot - TOP);
  const [first, second] = trend.thresholds;
  const crowded = first && second && Math.abs(y(first.value) - y(second.value)) < LABEL;

  const near = (e: PointerEvent<SVGSVGElement>) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setChosen(nearest(points, from + ((px - left - INSET) / (right - left - 2 * INSET)) * (to - from)));
  };
  const step = (e: KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!by) return;
    e.preventDefault();
    setChosen((held) => Math.min(points.length - 1, Math.max(0, (held ?? points.length - 1) + by)));
  };
  const seen = chosen === null ? undefined : points[chosen];

  return (
    <>
      <svg
        width={width}
        height={height}
        role="img"
        tabIndex={0}
        aria-label={t("trend.of", { name: trend.title })}
        onPointerMove={near}
        onPointerDown={near}
        onPointerLeave={() => setChosen(null)}
        onBlur={() => setChosen(null)}
        onKeyDown={step}
      >
        {ticks.map((v) => (
          <g key={v}>
            <line x1={left} x2={right} y1={y(v)} y2={y(v)} stroke={v === 0 ? "var(--line-2)" : "var(--line)"} />
            <text x={left - 6} y={y(v) + 4} textAnchor="end">
              {amount(v)}
            </text>
          </g>
        ))}
        {to > from &&
          timeTicks(from, to, Math.max(2, Math.floor((right - left) / PER_TICK))).map((tick) => (
            <text key={tick.at} x={x(tick.at)} y={height - 6} textAnchor="middle">
              {tick.label}
            </text>
          ))}
        <path d={line(points, x, y, every)} fill="none" stroke={LINE} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {trend.thresholds.map((l, i) => {
          const aside = crowded && i === 1;
          return (
            <g key={`${l.level}.${l.value}`}>
              <line x1={left} x2={right} y1={y(l.value)} y2={y(l.value)} stroke={COLOR[l.level]} strokeWidth={1.5} strokeDasharray="5 4" />
              <text className={styles.limit} x={aside ? right - 6 : left + 6} y={y(l.value) - 6} textAnchor={aside ? "end" : "start"}>
                {t("trend.limit", { level: LEVEL[l.level], number: amount(l.value, trend.unit) })}
              </text>
            </g>
          );
        })}
        {points.length === 1 && <circle cx={x(from)} cy={y(points[0]!.value)} r={4.5} fill={LINE} />}
        {seen && (
          <>
            <line x1={x(seen.at)} x2={x(seen.at)} y1={TOP} y2={foot} stroke="var(--fg-4)" />
            <circle cx={x(seen.at)} cy={y(seen.value)} r={4.5} fill={LINE} stroke="var(--bg-1)" strokeWidth={2} />
          </>
        )}
      </svg>
      {seen && (
        <div className={styles.tip} role="status" style={x(seen.at) > width / 2 ? { right: width - x(seen.at) + 12 } : { left: x(seen.at) + 12 }}>
          <div>{moment(seen.at)}</div>
          <b>{amount(seen.value, trend.unit)}</b>
        </div>
      )}
    </>
  );
}

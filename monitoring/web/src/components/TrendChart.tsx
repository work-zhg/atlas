"use client";

import type { TrendOut } from "@atlas/api-types/monitoring";
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { t } from "@/i18n";
import { amount } from "@/lib/format";
import { axis, labelled, lastOf, line, reached, slots, type Slot } from "@/lib/trend";

import styles from "./biz.module.css";
import { LEVEL } from "./tags";

const TOP = 14;
const FOOT = 24;
const RIGHT = 10;
const PER_CHAR = 6.8;
const LABEL = 16;
const NARROW = 420;
const COLOR = { critical: "#dc2626", warning: "#b45309" } as const;
const NOW = "var(--primary)";
const BEFORE = "var(--fg-4)";

const plain = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 6 });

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

export function TrendChart({ trend, name, height = 220 }: { trend: TrendOut; name: string; height?: number }) {
  const [box, width] = useWidth();
  const days = slots(trend.span, trend.current, trend.previous);
  return (
    <>
      <Legend trend={trend} days={days} name={name} />
      <div ref={box} className={styles.chart} style={{ height }}>
        {width > 0 && days.length > 0 && <Plot trend={trend} days={days} name={name} width={width} height={height} />}
      </div>
    </>
  );
}

function said(trend: TrendOut, value: number | null | undefined) {
  return value == null ? "—" : amount(value, trend.unit, trend.digits);
}

function Legend({ trend, days, name }: { trend: TrendOut; days: Slot[]; name: string }) {
  const now = trend.current.at(-1)?.value;
  if (trend.span === "day") {
    return (
      <div className={styles.legend}>
        <span>
          <i aria-hidden /> {t("trend.daily", { metric: name })} <b>{said(trend, now)}</b>
        </span>
      </div>
    );
  }
  const before = days.map((d) => d.before);
  const last = lastOf(before);
  return (
    <div className={styles.legend}>
      <span>
        <i aria-hidden /> {t("span.month")} <b>{said(trend, now)}</b>
      </span>
      {last >= 0 && (
        <span>
          <i aria-hidden className={styles.before} /> {t("trend.lastMonth")} <b>{said(trend, before[last])}</b>
        </span>
      )}
    </div>
  );
}

function Plot({ trend, days, name, width, height }: { trend: TrendOut; days: Slot[]; name: string; width: number; height: number }) {
  const [at, setAt] = useState<number | null>(null);
  const now = days.map((d) => d.now);
  const before = days.map((d) => d.before);
  const { low, high, ticks } = axis([...now, ...before, ...trend.thresholds.map((l) => l.value)].filter((v) => v !== null));
  const left = 12 + Math.max(...ticks.map((v) => plain(v).length)) * PER_CHAR;
  const right = width - RIGHT;
  const foot = height - FOOT;
  const gap = days.length > 1 ? (right - left - 12) / (days.length - 1) : 0;
  const x = (i: number) => left + 6 + i * gap;
  const y = (v: number) => foot - ((v - low) / (high - low)) * (foot - TOP);
  const [first, second] = trend.thresholds;
  const crowded = first && second && Math.abs(y(first.value) - y(second.value)) < LABEL;

  const near = (e: PointerEvent<SVGSVGElement>) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setAt(Math.min(days.length - 1, Math.max(0, gap ? Math.round((px - left - 6) / gap) : 0)));
  };
  const step = (e: KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!by) return;
    e.preventDefault();
    setAt((held) => Math.min(days.length - 1, Math.max(0, (held ?? lastOf(now)) + by)));
  };
  const seen = at === null ? undefined : days[at];

  return (
    <>
      <svg
        width={width}
        height={height}
        role="img"
        tabIndex={0}
        aria-label={t("trend.of", { name })}
        onPointerMove={near}
        onPointerDown={near}
        onPointerLeave={() => setAt(null)}
        onBlur={() => setAt(null)}
        onKeyDown={step}
      >
        {ticks.map((v) => (
          <g key={v}>
            <line x1={left} x2={right} y1={y(v)} y2={y(v)} stroke={v === 0 ? "var(--line-2)" : "var(--line)"} />
            <text x={left - 6} y={y(v) + 4} textAnchor="end">
              {plain(v)}
            </text>
          </g>
        ))}
        {labelled(trend.span, days.length, width < NARROW).map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor="middle">
            {trend.span === "month" ? t("trend.dayOfMonth", { day: days[i]!.label }) : days[i]!.label}
          </text>
        ))}
        <path d={line(before, x, y)} fill="none" stroke={BEFORE} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        <path d={line(now, x, y)} fill="none" stroke={NOW} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {trend.thresholds.map((l, i) => {
          const aside = crowded && i === 1;
          return (
            <g key={l.level}>
              <line x1={left} x2={right} y1={y(l.value)} y2={y(l.value)} stroke={COLOR[l.level]} strokeWidth={1.5} strokeDasharray="5 4" />
              <text className={styles.limit} x={aside ? right - 6 : left + 6} y={y(l.value) - 6} textAnchor={aside ? "end" : "start"}>
                {t("trend.limit", { level: LEVEL[l.level], number: amount(l.value, trend.unit) })}
              </text>
            </g>
          );
        })}
        {trend.thresholds.map((l) => {
          const i = now.findIndex((v) => reached(l, v));
          return i < 0 ? null : <circle key={l.level} cx={x(i)} cy={y(now[i]!)} r={4.5} fill={COLOR[l.level]} stroke="var(--bg-1)" strokeWidth={2} />;
        })}
        {at !== null && seen && (
          <>
            <line x1={x(at)} x2={x(at)} y1={TOP} y2={foot} stroke="var(--fg-4)" />
            {seen.before !== null && <circle cx={x(at)} cy={y(seen.before)} r={4.5} fill={BEFORE} stroke="var(--bg-1)" strokeWidth={2} />}
            {seen.now !== null && <circle cx={x(at)} cy={y(seen.now)} r={4.5} fill={NOW} stroke="var(--bg-1)" strokeWidth={2} />}
          </>
        )}
      </svg>
      {at !== null && seen && (
        <div className={styles.tip} role="status" style={x(at) > width / 2 ? { right: width - x(at) + 12 } : { left: x(at) + 12 }}>
          {trend.span === "day" ? (
            <>
              <div>{seen.day}</div>
              <b>{said(trend, seen.now)}</b>
            </>
          ) : (
            <>
              <div>{t("trend.dayOfMonth", { day: seen.label })}</div>
              {seen.now !== null && (
                <div>
                  {t("span.month")} <b>{said(trend, seen.now)}</b>
                </div>
              )}
              {seen.before !== null && (
                <div>
                  {t("trend.lastMonth")} <b>{said(trend, seen.before)}</b>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </>
  );
}

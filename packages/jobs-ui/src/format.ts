import { useEffect, useState } from "react";

import type { InstanceJobOut } from "./api";

export function seconds(s: number): string {
  if (s >= 3600 && s % 3600 === 0) return `${s / 3600} 小时`;
  if (s >= 60 && s % 60 === 0) return `${s / 60} 分钟`;
  return `${Number(s.toFixed(2))} 秒`;
}

export function schedule(job: Pick<InstanceJobOut, "every" | "jitter">): string {
  return job.jitter > 0 ? `每 ${seconds(job.every)} ± ${seconds(job.jitter)}` : `每 ${seconds(job.every)}`;
}

export function duration(s: number): string {
  if (s < 1) return `${Math.round(s * 1000)} 毫秒`;
  if (s < 60) return `${s.toFixed(1)} 秒`;
  const m = Math.floor(s / 60);
  return `${m} 分 ${Math.round(s - m * 60)} 秒`;
}

export function clock(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  const hms = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  return d.toDateString() === new Date().toDateString() ? hms : `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${hms}`;
}

export function relative(iso: string, now: number): string {
  const diff = (new Date(iso).getTime() - now) / 1000;
  const abs = Math.abs(diff);
  const text =
    abs < 1 ? "" : abs < 60 ? `${Math.round(abs)} 秒` : abs < 3600 ? `${Math.round(abs / 60)} 分钟` : `${Math.round(abs / 3600)} 小时`;
  if (!text) return diff > 0 ? "马上" : "刚刚";
  return diff > 0 ? `约 ${text}后` : `${text}前`;
}

export function upcoming(iso: string, now: number): string {
  return new Date(iso).getTime() - now < 1000 ? "马上" : relative(iso, now);
}

export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

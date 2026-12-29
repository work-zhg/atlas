import { t } from "./i18n";
import type { InstanceJobOut } from "./api";

export function seconds(s: number): string {
  if (s >= 3600 && s % 3600 === 0) return t("time.hours", { value: s / 3600 });
  if (s >= 60 && s % 60 === 0) return t("time.minutes", { value: s / 60 });
  return t("time.seconds", { value: Number(s.toFixed(2)) });
}

export function schedule(job: Pick<InstanceJobOut, "every" | "jitter">): string {
  return job.jitter > 0 ? t("job.everyWithJitter", { every: seconds(job.every), jitter: seconds(job.jitter) }) : t("job.every", { every: seconds(job.every) });
}

export function duration(s: number): string {
  if (s < 1) return t("time.milliseconds", { value: Math.round(s * 1000) });
  if (s < 60) return t("time.seconds", { value: s.toFixed(1) });
  const m = Math.floor(s / 60);
  return t("time.minutesSeconds", { minutes: m, seconds: Math.round(s - m * 60) });
}

export function clock(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  const hms = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  return d.toDateString() === new Date().toDateString() ? hms : `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${hms}`;
}

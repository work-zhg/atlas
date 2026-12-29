import { t } from "../i18n";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const one = new Date(iso).getTime();
  if (Number.isNaN(one)) return "—";

  const diff = Date.now() - one;
  if (diff < MINUTE) return t("common.justNow");
  if (diff < HOUR) return t("ago.minutes", { count: Math.floor(diff / MINUTE) });
  if (diff < DAY) return t("ago.hours", { count: Math.floor(diff / HOUR) });
  if (diff < 2 * DAY) return t("common.yesterday");

  const d = new Date(one);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return sameYear ? `${mm}-${dd}` : `${d.getFullYear()}-${mm}-${dd}`;
}

export function compactNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  if (n < 1000) return String(n);
  if (n < 1_000_000) return `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`;
  return `${(n / 1_000_000).toFixed(1)}M`;
}

export function durationMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  return `${Math.floor(ms / 60_000)}m${Math.round((ms % 60_000) / 1000)}s`;
}

export function thinkingDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || ms < 1000) return t("span.underSecond");
  const secs = Math.round(ms / 1000);
  if (secs < 60) return t("span.seconds", { secs });
  const rest = secs % 60;
  return rest ? t("span.minutesSeconds", { mins: Math.floor(secs / 60), secs: rest }) : t("span.minutes", { mins: Math.floor(secs / 60) });
}

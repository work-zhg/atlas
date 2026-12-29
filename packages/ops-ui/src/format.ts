import { t } from "./i18n";

export { date as day, dateTime } from "@atlas/ui";

export function bytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return t("common.unlimited");
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v.toFixed(v >= 10 ? 0 : 1)} ${units[i]}`;
}

export function limit(n: number | null | undefined): string {
  return n === null || n === undefined ? t("common.unlimited") : String(n);
}

export const GB = 1024 * 1024 * 1024;

import { t } from "@/i18n";
import type { Level, UserStatus } from "./types";

export const STATUS: Record<UserStatus, { label: string; color: string }> = {
  active: { label: t("common.normal"), color: "green" },
  pending: { label: t("user.pending"), color: "blue" },
  locked: { label: t("user.locked"), color: "red" },
  disabled: { label: t("common.disabled"), color: "default" },
};

export const LEVEL: Record<Level, { label: string; color: string }> = {
  READ: { label: t("common.readOnly"), color: "default" },
  WRITE: { label: t("common.readWrite"), color: "blue" },
  OWNER: { label: "Owner", color: "purple" },
  NONE: { label: t("common.noPermission"), color: "default" },
};

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export const HOME_URL_RULE = { pattern: /^(\/(?![/\\])\S*|https?:\/\/\S+)$/, message: t("app.homeUrlRule") };

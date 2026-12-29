import { t } from "@/i18n";
import type { Op, VersionState } from "./types";

export { date, dateTime } from "@atlas/ui";

export function daysSince(iso: string | null | undefined): number | null {
  if (!iso) return null;
  return Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
}

export const OP_ORDER: Op[] = ["encrypt", "decrypt", "rewrap", "data_key"];
export const OP_TEXT: Record<Op, string> = { encrypt: t("op.encrypt"), decrypt: t("op.decrypt"), rewrap: t("op.rewrap"), data_key: t("op.dataKey") };
export const OP_OPTIONS = OP_ORDER.map((value) => ({ value, label: OP_TEXT[value] }));

export const VSTATE: Record<VersionState, { text: string; color: string }> = {
  primary: { text: t("key.primary"), color: "purple" },
  enabled: { text: t("state.decryptOnly"), color: "blue" },
  disabled: { text: t("common.disabled"), color: "warning" },
  pending_destroy: { text: t("state.pending"), color: "error" },
  destroyed: { text: t("state.destroyed"), color: "default" },
};

const CALLER_RE = /^[a-z][a-z0-9-]*$/;
export const KEY_RE = /^[a-z][a-z0-9]*([.-][a-z0-9]+)*$/;

export function callerProblem(code: string): string {
  if (!code) return t("caller.enterCode");
  if (code === "gateway") return t("caller.reserved");
  if (!CALLER_RE.test(code) || code.length > 64) return t("caller.codeRule");
  return "";
}

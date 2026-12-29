import type { Op, VersionState } from "./types";

export { date, dateTime } from "@atlas/ui";

export function daysSince(iso: string | null | undefined): number | null {
  if (!iso) return null;
  return Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
}

export const OP_ORDER: Op[] = ["encrypt", "decrypt", "rewrap", "data_key"];
export const OP_TEXT: Record<Op, string> = { encrypt: "加密", decrypt: "解密", rewrap: "重新加密", data_key: "数据密钥" };
export const OP_OPTIONS = OP_ORDER.map((value) => ({ value, label: OP_TEXT[value] }));

export const VSTATE: Record<VersionState, { text: string; color: string }> = {
  primary: { text: "主版本", color: "purple" },
  enabled: { text: "可解密", color: "blue" },
  disabled: { text: "已停用", color: "warning" },
  pending_destroy: { text: "待销毁", color: "error" },
  destroyed: { text: "已销毁", color: "default" },
};

const CALLER_RE = /^[a-z][a-z0-9-]*$/;
export const KEY_RE = /^[a-z][a-z0-9]*([.-][a-z0-9]+)*$/;

export function callerProblem(code: string): string {
  if (!code) return "请输入应用编码";
  if (code === "gateway") return "gateway 是保留编码";
  if (!CALLER_RE.test(code) || code.length > 64) return "只支持小写字母、数字和连字符，最多 64 个字符";
  return "";
}

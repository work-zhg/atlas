import type { Op, VersionState } from "./types";

const pad = (n: number) => String(n).padStart(2, "0");

/** 2026-11-29 */
export function date(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** 11-29 10:42:13 */
export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/** 多久以前：刚刚 / 5 分钟前 / 3 小时前 / 12 天前 */
export function ago(iso: string | null | undefined): string {
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "刚刚";
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`;
  if (s < 86400) return `${Math.floor(s / 3600)} 小时前`;
  return `${Math.floor(s / 86400)} 天前`;
}

export function daysSince(iso: string | null | undefined): number | null {
  if (!iso) return null;
  return Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
}

export function daysUntil(iso: string | null | undefined): number | null {
  if (!iso) return null;
  return Math.ceil((new Date(iso).getTime() - Date.now()) / 86_400_000);
}

export const fmtN = (n: number) => n.toLocaleString("en-US");

export const OP_ORDER: Op[] = ["encrypt", "decrypt", "rewrap", "data_key"];
export const OP_TEXT: Record<Op, string> = { encrypt: "加密", decrypt: "解密", rewrap: "换新", data_key: "数据密钥" };

/** 版本状态：名字、颜色、这个状态能做什么 */
export const VSTATE: Record<VersionState, { text: string; color: string; can: string }> = {
  primary: { text: "主版本", color: "purple", can: "加密、解密" },
  enabled: { text: "可解密", color: "blue", can: "只解密、换新" },
  disabled: { text: "已停用", color: "warning", can: "都拒，可恢复" },
  pending_destroy: { text: "待销毁", color: "error", can: "都拒，到期销毁，可撤销" },
  destroyed: { text: "已销毁", color: "default", can: "材料已删，永远解不开" },
};

/** 审计的操作：中文说法 */
export const ACTION_TEXT: Record<string, string> = {
  encrypt: "加密",
  decrypt: "解密",
  rewrap: "换新",
  data_key: "数据密钥",
  key_create: "建密钥",
  key_update: "改用途说明",
  key_rotate: "轮换",
  key_status: "停用 / 恢复密钥",
  version_disable: "停用版本",
  version_enable: "恢复版本",
  schedule_destroy: "计划销毁",
  cancel_destroy: "撤销销毁",
  destroy: "销毁",
  grant: "加调用方 / 操作",
  revoke: "去掉调用方 / 操作",
  root_rewrap: "换根",
};

export const OUTCOME: Record<string, { text: string; color: string }> = {
  ok: { text: "成功", color: "success" },
  denied: { text: "被拒", color: "error" },
  failed: { text: "失败", color: "warning" },
};

/** 被拒、失败的内部原因：给人看的说法 */
export const REASON_TEXT: Record<string, string> = {
  not_granted: "调用方不在这把密钥上，或没有这一项操作",
  key_not_found: "没有这个编码的密钥（拼错了？）",
  no_caller: "没写调用方（X-Caller-App）",
  gateway: "经 API 网关来的请求不能加解密",
  invalid_caller: "调用方编码格式不对",
  key_disabled: "整把密钥已停用",
  version_disabled: "这个版本已停用",
  version_pending_destroy: "这个版本待销毁",
  version_destroyed: "这个版本已销毁",
  version_not_found: "解不开：密文头里的版本不存在（被改过）",
  tag_mismatch: "解不开：校验码对不上（密文被改过）",
  malformed: "解不开：不是 KMS 的密文、或被截断了",
  too_large: "明文超过 32 KB",
  root_key_missing: "包材料的根密钥不在文件里",
  material_missing: "这个版本的材料不见了",
  material_unwrap_failed: "根密钥解不开材料",
};

/** 调用方编码：小写字母、数字、连字符（= X-Caller-App） */
export const CALLER_RE = /^[a-z][a-z0-9-]*$/;
/** 密钥编码：小写字母、数字、点、连字符 */
export const KEY_RE = /^[a-z][a-z0-9]*([.-][a-z0-9]+)*$/;

/** 加调用方时的校验：格式、保留编码、重复 */
export function callerProblem(code: string, existing: string[]): string {
  if (!code) return "";
  if (code === "gateway") return "gateway 是人经 API 网关来的请求，不能加解密";
  if (!CALLER_RE.test(code) || code.length > 64) return "只能用小写字母、数字和连字符";
  if (existing.includes(code)) return "已经在列表里了";
  return "";
}

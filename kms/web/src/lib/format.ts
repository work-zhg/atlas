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

export const ACTION_TEXT: Record<string, string> = {
  encrypt: "加密",
  decrypt: "解密",
  rewrap: "重新加密",
  data_key: "数据密钥",
  key_create: "新建密钥",
  key_update: "编辑密钥",
  key_rotate: "轮换",
  key_status: "启用 / 停用密钥",
  version_disable: "停用版本",
  version_enable: "启用版本",
  schedule_destroy: "计划销毁",
  cancel_destroy: "取消销毁",
  destroy: "销毁",
  grant: "授权应用",
  revoke: "取消授权",
  root_rewrap: "更换根密钥",
};

export const OUTCOME: Record<string, { text: string; color: string }> = {
  ok: { text: "成功", color: "success" },
  denied: { text: "拒绝", color: "error" },
  failed: { text: "失败", color: "warning" },
};

export const REASON_TEXT: Record<string, string> = {
  not_granted: "应用未授权该操作",
  key_not_found: "密钥不存在",
  no_caller: "缺少请求头 X-Caller-App",
  gateway: "不支持经 API 网关加解密",
  invalid_caller: "应用编码格式错误",
  key_disabled: "密钥已停用",
  version_disabled: "密钥版本已停用",
  version_pending_destroy: "密钥版本待销毁",
  version_destroyed: "密钥版本已销毁",
  version_not_found: "密文中的密钥版本不存在",
  tag_mismatch: "密文校验失败",
  malformed: "密文格式错误或不完整",
  too_large: "明文超过 32 KB",
  root_key_missing: "缺少对应的根密钥",
  material_missing: "密钥版本的材料丢失",
  material_unwrap_failed: "根密钥无法解密密钥材料",
};

const CALLER_RE = /^[a-z][a-z0-9-]*$/;
export const KEY_RE = /^[a-z][a-z0-9]*([.-][a-z0-9]+)*$/;

export function callerProblem(code: string): string {
  if (!code) return "请输入应用编码";
  if (code === "gateway") return "gateway 是保留编码";
  if (!CALLER_RE.test(code) || code.length > 64) return "只支持小写字母、数字和连字符，最多 64 个字符";
  return "";
}

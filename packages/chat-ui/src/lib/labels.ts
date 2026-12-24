/**
 * 编码 → 给人看的文字。网页和手机 App 都从这里取，所以不依赖 DOM、不依赖组件库。
 *
 * ★ 加一种取值只改这里。连接器（atlas-connect）单独安装、不带前端代码，权限模式的名称它自己有一份，
 *   由它的测试和这里比对。
 */
import type { CliSpecIn, FeedbackIn } from "@atlas/api-types/agent";

import type { ApprovalMode, PermissionMode } from "./events";

export interface Choice<T extends string> {
  value: T;
  label: string;
  hint: string;
}

// ── 执行前确认（原生智能体的审批模式）

export const APPROVAL_MODES: readonly Choice<ApprovalMode>[] = [
  { value: "auto", label: "自动", hint: "常规操作直接执行，有风险的先问你" },
  { value: "manual", label: "手动", hint: "每次动手前都先问你" },
  { value: "plan", label: "先规划", hint: "先给出计划，你确认后再执行" },
];

/** 句子里用的短名：「批准，手动执行」 */
export const APPROVAL_MODE_LABEL: Record<ApprovalMode, string> = {
  plan: "规划",
  manual: "手动",
  auto: "自动",
};

export function approvalMode(mode: ApprovalMode): Choice<ApprovalMode> {
  return APPROVAL_MODES.find((m) => m.value === mode) ?? APPROVAL_MODES[0]!;
}

// ── CLI 的权限模式

export type CliMode = CliSpecIn["permission_mode"];

/** 由宽到严 */
export const CLI_MODES: readonly Choice<CliMode>[] = [
  { value: "auto", label: "自动", hint: "常规操作直接做，有风险的会拒绝" },
  { value: "accept_edits", label: "接受编辑", hint: "改文件不用问，运行命令前先问你" },
  { value: "manual", label: "手动", hint: "每次操作前都先问你" },
  { value: "plan", label: "仅规划", hint: "只分析和出方案，不改任何东西" },
];

/** 连接器报告的是 CLI 协议里的编号，和平台取值写法不同 */
const FROM_PROTOCOL: Record<string, CliMode> = { acceptEdits: "accept_edits", default: "manual" };

/** 认不出的（以后新增的）原样显示 */
export function cliModeLabel(mode: PermissionMode | null | undefined, missing = "不支持"): string {
  if (!mode) return missing;
  const value = FROM_PROTOCOL[mode] ?? mode;
  return CLI_MODES.find((m) => m.value === value)?.label ?? mode;
}

// ── MCP 工具的定义和保存时不一样了

const MCP_DRIFT: Record<string, string> = {
  used: "定义与保存时不一致，已照常使用新定义",
  blocked: "定义与保存时不一致，本轮未装载",
  pending_review: "定义尚未复核，本轮未装载",
  rejected: "定义复核未通过，本轮未装载",
};

export function mcpDriftText(action: string): string {
  return MCP_DRIFT[action] ?? action;
}

// ── 「没帮助」的原因：存编码，这里只管显示

export type FeedbackReason = NonNullable<FeedbackIn["reasons"]>[number];

export const FEEDBACK_REASONS: readonly { value: FeedbackReason; label: string }[] = [
  { value: "inaccurate", label: "内容不准确" },
  { value: "misunderstood", label: "没理解我的意思" },
  { value: "verbose", label: "太啰嗦" },
  { value: "wrong_action", label: "操作有误" },
  { value: "other", label: "其他" },
];

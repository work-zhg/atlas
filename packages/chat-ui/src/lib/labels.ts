import type { CliSpecIn, FeedbackIn } from "@atlas/api-types/agent";

import { t } from "../i18n";
import type { ApprovalMode, PermissionMode } from "./events";

export interface Choice<T extends string> {
  value: T;
  label: string;
  hint: string;
}

export const APPROVAL_MODES: readonly Choice<ApprovalMode>[] = [
  { value: "auto", label: t("mode.auto"), hint: t("mode.autoHint") },
  { value: "manual", label: t("mode.manual"), hint: t("mode.manualHint") },
  { value: "plan", label: t("mode.planFirst"), hint: t("mode.planFirstHint") },
];

export const APPROVAL_MODE_LABEL: Record<ApprovalMode, string> = {
  plan: t("mode.plan"),
  manual: t("mode.manual"),
  auto: t("mode.auto"),
};

export function approvalMode(mode: ApprovalMode): Choice<ApprovalMode> {
  return APPROVAL_MODES.find((m) => m.value === mode) ?? APPROVAL_MODES[0]!;
}

export type CliMode = CliSpecIn["permission_mode"];

export const CLI_MODES: readonly Choice<CliMode>[] = [
  { value: "auto", label: t("mode.auto"), hint: t("cliMode.autoHint") },
  { value: "accept_edits", label: t("cliMode.acceptEdits"), hint: t("cliMode.acceptEditsHint") },
  { value: "manual", label: t("mode.manual"), hint: t("cliMode.manualHint") },
  { value: "plan", label: t("cliMode.planOnly"), hint: t("cliMode.planOnlyHint") },
];

const FROM_PROTOCOL: Record<string, CliMode> = { acceptEdits: "accept_edits", default: "manual" };

export function cliModeLabel(mode: PermissionMode | null | undefined, missing = t("common.unsupported")): string {
  if (!mode) return missing;
  const value = FROM_PROTOCOL[mode] ?? mode;
  return CLI_MODES.find((m) => m.value === value)?.label ?? mode;
}

const MCP_DRIFT: Record<string, string> = {
  used: t("mcpDrift.used"),
  blocked: t("mcpDrift.blocked"),
  pending_review: t("mcpDrift.pendingReview"),
  rejected: t("mcpDrift.rejected"),
};

export function mcpDriftText(action: string): string {
  return MCP_DRIFT[action] ?? action;
}

export type FeedbackReason = NonNullable<FeedbackIn["reasons"]>[number];

export const FEEDBACK_REASONS: readonly { value: FeedbackReason; label: string }[] = [
  { value: "inaccurate", label: t("feedback.inaccurate") },
  { value: "misunderstood", label: t("feedback.misunderstood") },
  { value: "verbose", label: t("feedback.verbose") },
  { value: "wrong_action", label: t("feedback.wrongAction") },
  { value: "other", label: t("feedback.other") },
];

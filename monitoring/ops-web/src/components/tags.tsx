import { Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import type { ConfigRow, Level, MessageStatus } from "@/lib/monitoring";

export const LEVEL: Record<Level, string> = { critical: t("severity.critical"), warning: t("severity.warning") };

export function LevelTag({ level }: { level: string }) {
  if (!level) return null;
  return <Tag color={level === "critical" ? "error" : "warning"}>{LEVEL[level as Level] ?? level}</Tag>;
}

const MESSAGE: Record<MessageStatus, [string, string]> = {
  waiting: [t("message.pending"), "processing"],
  sent: [t("common.succeeded"), "success"],
  partial: [t("message.partlyFailed"), "warning"],
  failed: [t("common.failed"), "error"],
};
export const MESSAGE_STATUS = Object.entries(MESSAGE).map(([value, [label]]) => ({ value: value as MessageStatus, label }));

export function MessageState({ status, error, attempts = 1 }: { status: MessageStatus; error: string | null; attempts?: number }) {
  const [label, color] = MESSAGE[status];
  return (
    <>
      <Tag color={color}>{label}</Tag>
      {error && (
        <div className="ops-sub">
          {error}
          {attempts > 1 && t("message.retried", { count: attempts - 1 })}
        </div>
      )}
    </>
  );
}

const STATE: Record<ConfigRow["state"], [string, string]> = { on: [t("rule.on"), "success"], off: [t("rule.off"), "default"], draft: [t("common.draft"), "default"] };

export function StateTags({ row, children }: { row: Pick<ConfigRow, "state" | "release" | "dirty">; children?: ReactNode }) {
  const { state, release } = row;
  const [label, color] = STATE[state];
  return (
    <span className="ops-tags">
      {release?.status === "applying" ? <Tag color="processing">{t("rule.publishing")}</Tag> : <Tag color={color}>{label}</Tag>}
      {release?.status === "reverted" && (
        <Tooltip title={release.reason}>
          <Tag color="error">{t("rule.publishFailed")}</Tag>
        </Tooltip>
      )}
      {row.dirty && state !== "draft" && <Tag color="warning">{t("rule.unpublished")}</Tag>}
      {children}
    </span>
  );
}

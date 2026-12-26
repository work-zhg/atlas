import { Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import type { ConfigRow, Level, MessageStatus } from "@/lib/monitoring";

export const LEVEL: Record<Level, string> = { critical: "严重", warning: "警告" };

export function LevelTag({ level }: { level: string }) {
  if (!level) return null;
  return <Tag color={level === "critical" ? "error" : "warning"}>{LEVEL[level as Level] ?? level}</Tag>;
}

const MESSAGE: Record<MessageStatus, [string, string]> = {
  waiting: ["待发送", "processing"],
  sent: ["成功", "success"],
  partial: ["部分失败", "warning"],
  failed: ["失败", "error"],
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
          {attempts > 1 && `（已重试 ${attempts - 1} 次）`}
        </div>
      )}
    </>
  );
}

const STATE: Record<ConfigRow["state"], [string, string]> = { on: ["启用", "success"], off: ["停用", "default"], draft: ["草稿", "default"] };

export function StateTags({ row, children }: { row: Pick<ConfigRow, "state" | "release" | "dirty">; children?: ReactNode }) {
  const { state, release } = row;
  const [label, color] = STATE[state];
  return (
    <span className="ops-tags">
      {release?.status === "applying" ? <Tag color="processing">发布中</Tag> : <Tag color={color}>{label}</Tag>}
      {release?.status === "reverted" && (
        <Tooltip title={release.reason}>
          <Tag color="error">发布失败</Tag>
        </Tooltip>
      )}
      {row.dirty && state !== "draft" && <Tag color="warning">有未发布的修改</Tag>}
      {children}
    </span>
  );
}

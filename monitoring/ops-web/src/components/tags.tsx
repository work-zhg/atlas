import type { ReactNode } from "react";

import { Tag, Tooltip } from "antd";

import type { ConfigRow, Level, MessageStatus } from "@/lib/monitoring";

export const LEVEL: Record<Level, string> = { critical: "严重", warning: "警告" };

/** 基础告警的级别是 Prometheus 规则里写的，可能不是这两种 */
export function LevelTag({ level }: { level: string }) {
  if (!level) return null;
  return <Tag color={level === "critical" ? "error" : "warning"}>{LEVEL[level as Level] ?? level}</Tag>;
}

const MESSAGE: Record<MessageStatus, [string, string]> = {
  waiting: ["待发送", "processing"],
  sent: ["已发送", "success"],
  partial: ["部分退回", "warning"],
  failed: ["发送失败", "error"],
};
export const MESSAGE_STATUS = Object.entries(MESSAGE).map(([value, [label]]) => ({ value: value as MessageStatus, label }));

export function MessageTag({ status }: { status: MessageStatus }) {
  const [label, color] = MESSAGE[status];
  return <Tag color={color}>{label}</Tag>;
}

const hint = (title: string | null | undefined, tag: ReactNode) => (title ? <Tooltip title={title}>{tag}</Tooltip> : tag);

/** 一条配置现在怎么样：正在生效、没生效、没启用、改了没发布 */
export function StateTags({ row }: { row: Pick<ConfigRow, "state" | "release" | "dirty"> }) {
  const { state, release } = row;
  return (
    <>
      {release?.status === "applying" ? (
        <Tag color="processing">正在生效</Tag>
      ) : state === "draft" ? (
        <Tag>未发布</Tag>
      ) : state === "off" ? (
        <Tag>已停用</Tag>
      ) : (
        <Tag color="success">已启用</Tag>
      )}
      {release?.status === "reverted" && hint(release.reason, <Tag color="error">上次发布没生效</Tag>)}
      {row.dirty && state !== "draft" && <Tag color="warning">有未发布的修改</Tag>}
    </>
  );
}

export const holdText = (seconds: number) => (seconds ? `持续 ${Math.round(seconds / 6) / 10} 分钟` : "立即触发");

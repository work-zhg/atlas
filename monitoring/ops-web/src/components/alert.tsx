import { opsUrl } from "@atlas/ops-ui";
import { Tag } from "antd";

import type { Alert } from "@/lib/monitoring";

export const KIND: Record<Alert["kind"], string> = { business: "业务告警", base: "系统告警" };

export function AlertTag({ alert }: { alert: Alert }) {
  if (alert.ended_at) return <Tag color="success">已恢复</Tag>;
  if (alert.silence) return <Tag>已静默</Tag>;
  return <Tag color="error">触发中</Tag>;
}

export const logsUrl = (a: Alert) => (a.service ? opsUrl("logquery", `/search?service=${encodeURIComponent(a.service)}`) : null);

export function lasted(a: Alert): string {
  const minutes = Math.floor(((a.ended_at ? Date.parse(a.ended_at) : Date.now()) - Date.parse(a.started_at)) / 60_000);
  if (minutes < 1) return "< 1 分钟";
  if (minutes < 60) return `${minutes} 分钟`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} 小时 ${minutes % 60} 分钟`;
  return `${Math.floor(hours / 24)} 天 ${hours % 24} 小时`;
}

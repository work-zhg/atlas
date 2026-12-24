"use client";

/** 数据平台各页共用的状态标签和小格式 */
import { Tag } from "antd";

import type { BatchStatus, FailureKind, Run, RunStatus } from "@/lib/pipeline";

const RUN: Record<RunStatus, [string, string]> = {
  waiting: ["等上游", "default"],
  queued: ["排队", "default"],
  running: ["在跑", "processing"],
  publishing: ["正在换上", "processing"],
  succeeded: ["成功", "success"],
  failed: ["失败", "error"],
  cancelled: ["已取消", "default"],
};

const BATCH: Record<BatchStatus, [string, string]> = {
  running: ["在跑", "processing"],
  done: ["完成", "success"],
  stuck: ["停住了，等人处理", "error"],
  cancelled: ["已取消", "default"],
};

/** 失败的种类：说清楚会不会自己好、该谁处理 */
export const FAILURE: Record<FailureKind, string> = {
  transient: "临时故障，会自动重试",
  stalled: "一直没有进展，会自动重试",
  config: "配置或账号不对，要改好再重跑",
  check: "数据检查没通过，这一天没有发布",
  sql: "加工语句报错",
};

export function RunTag({ run }: { run: Pick<Run, "status" | "retry_at"> }) {
  const [text, color] = RUN[run.status];
  if (run.retry_at)
    return <Tag color="warning">{new Date(run.retry_at).toLocaleTimeString("zh-CN", { hour12: false, hour: "2-digit", minute: "2-digit" })} 重试</Tag>;
  return <Tag color={color}>{text}</Tag>;
}

export function BatchTag({ status }: { status: BatchStatus }) {
  const [text, color] = BATCH[status];
  return <Tag color={color}>{text}</Tag>;
}

/** 用了多久：还没结束就算到现在 */
export function elapsed(from: string | null, to: string | null): string {
  if (!from) return "—";
  const s = Math.max(0, Math.round(((to ? new Date(to).getTime() : Date.now()) - new Date(from).getTime()) / 1000));
  if (s < 1) return "不到 1 秒";
  if (s < 60) return `${s} 秒`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m} 分 ${s % 60} 秒` : `${Math.floor(m / 60)} 小时 ${m % 60} 分`;
}

export const count = (n: number | null | undefined) => (n == null ? "—" : n.toLocaleString("zh-CN"));

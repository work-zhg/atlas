"use client";

import { Tag } from "antd";

import type { BatchStatus, FailureKind, Run, RunStatus } from "@/lib/pipeline";

const RUN: Record<RunStatus, [string, string]> = {
  waiting: ["等待上游", "default"],
  queued: ["排队中", "default"],
  running: ["运行中", "processing"],
  publishing: ["发布中", "processing"],
  succeeded: ["成功", "success"],
  failed: ["失败", "error"],
  cancelled: ["已取消", "default"],
};

const BATCH: Record<BatchStatus, [string, string]> = {
  running: ["运行中", "processing"],
  done: ["成功", "success"],
  stuck: ["失败", "error"],
  cancelled: ["已取消", "default"],
};

const FAILURE: Record<FailureKind, [string, string]> = {
  transient: ["临时故障", "自动重试后仍失败，请处理后重新执行"],
  stalled: ["执行无进展", "自动重试后仍失败，请处理后重新执行"],
  config: ["配置或账号错误", "请修正后重新执行"],
  check: ["数据校验未通过", "未发布"],
  sql: ["加工语句执行错误", "请修正后重新执行"],
};

export function failureText(run: Pick<Run, "status" | "retry_at" | "failure_kind">): string | null {
  if (!run.failure_kind || run.status === "succeeded") return null;
  const [cause, next] = FAILURE[run.failure_kind];
  if (run.status === "failed") return `${cause}，${next}`;
  if (run.status === "running" || run.status === "publishing") return `${cause}，正在重试`;
  return run.retry_at ? `${cause}，将自动重试` : cause;
}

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

export function elapsed(from: string | null, to: string | null): string {
  if (!from) return "—";
  const s = Math.max(0, Math.round(((to ? new Date(to).getTime() : Date.now()) - new Date(from).getTime()) / 1000));
  if (s < 1) return "< 1 秒";
  if (s < 60) return `${s} 秒`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m} 分 ${s % 60} 秒` : `${Math.floor(m / 60)} 小时 ${m % 60} 分`;
}

export const count = (n: number | null | undefined) => (n == null ? "—" : n.toLocaleString("zh-CN"));

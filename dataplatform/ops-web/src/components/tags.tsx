"use client";

import { dateTime } from "@atlas/ui";
import { locale } from "@atlas/web-core";
import { Tag } from "antd";

import { t } from "@/i18n";
import type { BatchStatus, FailureKind, Run, RunStatus } from "@/lib/pipeline";

const RUN: Record<RunStatus, [string, string]> = {
  waiting: [t("run.waitingUpstream"), "default"],
  queued: [t("common.queued"), "default"],
  running: [t("common.running"), "processing"],
  publishing: [t("run.publishing"), "processing"],
  succeeded: [t("common.succeeded"), "success"],
  failed: [t("common.failed"), "error"],
  cancelled: [t("common.canceled"), "default"],
};

const BATCH: Record<BatchStatus, [string, string]> = {
  running: [t("common.running"), "processing"],
  done: [t("common.succeeded"), "success"],
  stuck: [t("common.failed"), "error"],
  cancelled: [t("common.canceled"), "default"],
};

const FAILURE: Record<FailureKind, [string, string]> = {
  transient: [t("error.transient"), t("error.transientNext")],
  stalled: [t("error.stuck"), t("error.transientNext")],
  config: [t("error.config"), t("error.fixAndRerun")],
  check: [t("error.check"), t("error.notPublished")],
  sql: [t("error.sql"), t("error.fixAndRerun")],
};

export function failureText(run: Pick<Run, "status" | "retry_at" | "failure_kind">): string | null {
  if (!run.failure_kind || run.status === "succeeded") return null;
  const [cause, next] = FAILURE[run.failure_kind];
  if (run.status === "failed") return t("error.causeNext", { cause, next });
  if (run.status === "running" || run.status === "publishing") return t("error.retrying", { cause });
  return run.retry_at ? t("error.willRetry", { cause }) : cause;
}

export function RunTag({ run }: { run: Pick<Run, "status" | "retry_at"> }) {
  const [text, color] = RUN[run.status];
  if (run.retry_at)
    return <Tag color="warning">{t("run.retryAt", { time: dateTime(run.retry_at).slice(11, 16) })}</Tag>;
  return <Tag color={color}>{text}</Tag>;
}

export function BatchTag({ status }: { status: BatchStatus }) {
  const [text, color] = BATCH[status];
  return <Tag color={color}>{text}</Tag>;
}

export function elapsed(from: string | null, to: string | null): string {
  if (!from) return "—";
  const s = Math.max(0, Math.round(((to ? new Date(to).getTime() : Date.now()) - new Date(from).getTime()) / 1000));
  if (s < 1) return t("time.underSecond");
  if (s < 60) return t("time.seconds", { seconds: s });
  const m = Math.floor(s / 60);
  return m < 60 ? t("time.minutes", { minutes: m, seconds: s % 60 }) : t("time.hours", { hours: Math.floor(m / 60), minutes: m % 60 });
}

export const count = (n: number | null | undefined) => (n == null ? "—" : n.toLocaleString(locale()));

"use client";

import { Icon, type IconName } from "@atlas/ui";
import { Tooltip } from "antd";
import type { ReactNode } from "react";

import type { Failure, FieldKind } from "@/lib/types";

const KIND_MARK: Record<FieldKind | "metric", [string, string]> = {
  time: ["日", "时间"],
  dimension: ["Ab", "维度"],
  number: ["#", "数值"],
  metric: ["Σ", "指标"],
};

export function FieldType({ kind }: { kind: FieldKind | "metric" }) {
  const [mark, text] = KIND_MARK[kind];
  return (
    <span className="rp-ft" data-k={kind} title={text} aria-label={text}>
      {mark}
    </span>
  );
}

const FAILURE_ICON: Record<string, IconName> = {
  NO_PERMISSION: "lock",
  FIELD_CHANGED: "warn",
  METRIC_DELETED: "warn",
  METRIC_BROKEN: "warn",
  DATASET_DELETED: "warn",
  CONNECTION_DELETED: "warn",
  CONNECTION_REVOKED: "warn",
  TIMEOUT: "clock",
  UNREACHABLE: "alert",
};

const FAILURE_TITLE: Record<string, string> = {
  NO_PERMISSION: "无查看权限",
  FIELD_CHANGED: "字段已变更",
  METRIC_DELETED: "指标已删除",
  METRIC_BROKEN: "指标无法计算",
  DATASET_DELETED: "数据集已删除",
  CONNECTION_DELETED: "数据源已删除",
  CONNECTION_REVOKED: "数据源已停用",
  TIMEOUT: "查询超时",
  UNREACHABLE: "数据源连接失败",
  BUSY: "排队中",
  BAD_QUERY: "图表未配置完整",
};

const RETRYABLE = new Set(["TIMEOUT", "UNREACHABLE", "FAILED"]);

export function FailureView({
  failure,
  small,
  onRetry,
  retrying,
}: {
  failure: Failure;
  small?: boolean;
  onRetry?: () => void;
  retrying?: boolean;
}) {
  const busy = failure.code === "BUSY";
  return (
    <div className="rp-msg" role="status">
      <span className="rp-row" style={{ gap: 6 }}>
        {busy ? <span className="rp-spin" /> : <Icon name={FAILURE_ICON[failure.code] ?? "alert"} size={15} />}
        <b>{FAILURE_TITLE[failure.code] ?? "加载失败"}</b>
      </span>
      {!small && <span className="s">{failure.message}</span>}
      {onRetry && RETRYABLE.has(failure.code) && (retrying ? <span className="rp-muted">重试中…</span> : <a onClick={onRetry}>重试</a>)}
    </div>
  );
}

export function Hint({ children, tone }: { children: ReactNode; tone?: "ok" | "warn" | "bad" }) {
  const color = tone === "ok" ? "var(--success)" : tone === "warn" ? "#b45309" : tone === "bad" ? "var(--danger)" : "var(--fg-3)";
  return (
    <span className="rp-row rp-sm" style={{ color, gap: 5, alignItems: "flex-start" }}>
      <Icon name={tone === "ok" ? "check" : tone ? "warn" : "info"} size={14} style={{ marginTop: 3 }} />
      <span>{children}</span>
    </span>
  );
}

export function Help({ text }: { text: ReactNode }) {
  return (
    <Tooltip title={text}>
      <span className="rp-muted" style={{ display: "inline-flex", cursor: "help" }}>
        <Icon name="info" size={14} />
      </span>
    </Tooltip>
  );
}

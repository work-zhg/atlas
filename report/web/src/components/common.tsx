"use client";

/** 各页共用的小件：错误、头像、字段类型标、取不到数的说明。 */
import { Alert, Tooltip } from "antd";
import type { ReactNode } from "react";

import { ApiError } from "@/lib/api";
import type { Failure, FieldKind } from "@/lib/types";

import { Icon, type IconName } from "./Icon";

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return String(e);
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert type="error" showIcon message={errorText(error)} style={{ marginBottom: 16 }} />;
}

const COLORS = ["#6366f1", "#0ea5e9", "#f59e0b", "#10b981", "#ec4899", "#8b5cf6", "#14b8a6", "#ef4444"];
const colorOf = (s: string) => COLORS[[...s].reduce((a, c) => a + c.charCodeAt(0), 0) % COLORS.length]!;

export function Avatar({ name, size = 24 }: { name: string; size?: number }) {
  return (
    <span
      className="rp-avatar"
      style={{ width: size, height: size, fontSize: Math.round(size * 0.46), background: colorOf(name) }}
      aria-hidden
    >
      {/^[\x00-\x7f]+$/.test(name) ? name.slice(0, 1).toUpperCase() : name.slice(0, 1)}
    </span>
  );
}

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
  CONNECTION_DELETED: "分析库已删除",
  CONNECTION_REVOKED: "分析库已停用",
  TIMEOUT: "查询超时",
  UNREACHABLE: "数据源连接失败",
  BUSY: "排队中",
  BAD_QUERY: "图表未配置完整",
};

/** 每张图各自说明为什么取不到数；看板其他部分照常 */
export function FailureView({ failure, small }: { failure: Failure; small?: boolean }) {
  const busy = failure.code === "BUSY";
  return (
    <div className="rp-msg" role="status">
      <span className="rp-row" style={{ gap: 6 }}>
        {busy ? <span className="rp-spin" /> : <Icon name={FAILURE_ICON[failure.code] ?? "alert"} size={15} />}
        <b>{FAILURE_TITLE[failure.code] ?? "取不到数"}</b>
      </span>
      {!small && <span className="s">{failure.message}</span>}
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

export function download(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

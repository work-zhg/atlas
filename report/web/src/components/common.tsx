"use client";

import { Icon, type IconName } from "@atlas/ui";
import { Tooltip } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import type { Failure, FieldKind } from "@/lib/types";

const KIND_MARK: Record<FieldKind | "metric", [string, string]> = {
  time: [t("text.day"), t("common.time")],
  dimension: ["Ab", t("field.dimension")],
  number: ["#", t("field.number")],
  metric: ["Σ", t("dataset.metrics")],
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
  FIELD_CHANGED: "warn",
  METRIC_DELETED: "warn",
  METRIC_BROKEN: "warn",
  DATASET_DELETED: "warn",
  CONNECTION_DELETED: "warn",
  TIMEOUT: "clock",
  UNREACHABLE: "alert",
};

const FAILURE_TITLE: Record<string, string> = {
  FIELD_CHANGED: t("problem.fieldsChanged"),
  METRIC_DELETED: t("problem.metricDeleted"),
  METRIC_BROKEN: t("problem.metricBroken"),
  DATASET_DELETED: t("problem.datasetDeleted"),
  CONNECTION_DELETED: t("problem.sourceDeleted"),
  TIMEOUT: t("source.timeout"),
  UNREACHABLE: t("problem.sourceDown"),
  BUSY: t("common.queued"),
  BAD_QUERY: t("chart.incomplete"),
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
  if (failure.code === "NO_PERMISSION") {
    return (
      <div className="rp-msg" role="status" title={small ? failure.message : undefined}>
        <span className="rp-row" style={{ gap: 6 }}>
          <Icon name="lock" size={15} />
          {small ? t("dataset.noAccess") : failure.message}
        </span>
      </div>
    );
  }
  return (
    <div className="rp-msg" role="status">
      <span className="rp-row" style={{ gap: 6 }}>
        {busy ? <span className="rp-spin" /> : <Icon name={FAILURE_ICON[failure.code] ?? "alert"} size={15} />}
        <b>{FAILURE_TITLE[failure.code] ?? t("common.loadFailed")}</b>
      </span>
      {!small && <span className="s">{failure.message}</span>}
      {onRetry && RETRYABLE.has(failure.code) && (retrying ? <span className="rp-muted">{t("text.retrying")}</span> : <a onClick={onRetry}>{t("common.retry")}</a>)}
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

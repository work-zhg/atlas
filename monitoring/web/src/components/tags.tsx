import type { AlertState, EndReason, Engine, Level, NoticeKind, NoticeState, RuleRow, RuleState } from "@atlas/api-types/monitoring";
import { Tag } from "antd";

import { t } from "@/i18n";

import styles from "./biz.module.css";

export const LEVEL: Record<Level, string> = { critical: t("level.critical"), warning: t("level.warning") };
export const SOURCE: Record<Engine, string> = { sql: t("rule.fromViews"), promql: t("rule.fromMetrics") };

export function LevelTag({ level }: { level: Level }) {
  return <Tag color={level === "critical" ? "error" : "warning"}>{LEVEL[level]}</Tag>;
}

const ALERT: Record<AlertState, [string, string]> = {
  firing: [t("alert.firing"), "error"],
  silenced: [t("alert.silenced"), "default"],
  ended: [t("alert.recovered"), "success"],
};

export function AlertTag({ state }: { state: AlertState }) {
  const [label, color] = ALERT[state];
  return <Tag color={color}>{label}</Tag>;
}

export const END: Record<EndReason, string> = {
  back: t("end.back"),
  changed: t("end.changed"),
  stopped: t("end.stopped"),
};

const RULE: Record<RuleState, [string, string]> = {
  on: [t("rule.on"), "success"],
  off: [t("rule.off"), "default"],
  draft: [t("common.draft"), "default"],
};
export const RULE_STATES = (["on", "off", "draft"] as const).map((value) => ({ value, label: RULE[value][0] }));

export function RuleTags({ rule, firing = 0 }: { rule: Pick<RuleRow, "state" | "dirty">; firing?: number }) {
  const [label, color] = RULE[rule.state];
  return (
    <span className={styles.tags}>
      <Tag color={color}>{label}</Tag>
      {rule.dirty && <Tag color="warning">{t("rule.unpublished")}</Tag>}
      {firing > 0 && <Tag color="error">{t("alert.firing")}</Tag>}
    </span>
  );
}

export const NOTICE: Record<NoticeKind, string> = {
  fired: t("notice.fired"),
  level: t("notice.level"),
  reminder: t("notice.reminder"),
  recovered: t("notice.recovered"),
};

const SENT: Record<NoticeState, [string, string]> = {
  waiting: [t("notice.waiting"), "processing"],
  sent: [t("common.succeeded"), "success"],
  partial: [t("notice.partial"), "warning"],
  failed: [t("common.failed"), "error"],
  merged: [t("notice.merged"), "default"],
};

export function SentTag({ status, error }: { status: NoticeState; error: string | null }) {
  const [label, color] = SENT[status];
  return (
    <>
      <Tag color={color}>{label}</Tag>
      {error && <span className={styles.sub}>{error}</span>}
    </>
  );
}

export const sourceOf = ({ engine, views }: Pick<RuleRow, "engine" | "views">) => (engine === "promql" ? t("rule.fromMetrics") : views.join(t("common.listSeparator")));

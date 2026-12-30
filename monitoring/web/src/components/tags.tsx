import type { AlertState, BizAlertRow, EndReason, Level, NoticeKind, NoticeState, RuleRow, RuleState, Span } from "@atlas/api-types/monitoring";
import { Tag } from "antd";

import { t } from "@/i18n";

import styles from "./biz.module.css";

export const LEVEL: Record<Level, string> = { critical: t("level.critical"), warning: t("level.warning") };

export const SPAN: Record<Span, string> = { month: t("span.month"), day: t("common.yesterday") };
export const OVER: Record<Span, string> = { month: t("alert.overMonth"), day: t("alert.overDay") };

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
  new_period: t("end.newPeriod"),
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

export const objectOf = (alert: Pick<BizAlertRow, "object">) => alert.object || t("alert.whole");

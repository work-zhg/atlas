import type { AnyRule } from "@/api/scheduled-tasks";
import { t } from "@/i18n";
import { isChinese } from "@atlas/web-core";

export type RuleKind = "interval" | "daily" | "weekly" | "monthly" | "once" | "cron";
export type Weekday = Extract<AnyRule, { kind: "interval" }>["weekdays"][number];

export const EVERY_DAY: Weekday[] = [1, 2, 3, 4, 5, 6, 7];
export const WORKDAYS: Weekday[] = [1, 2, 3, 4, 5];
export const DAYS_OF_MONTH = Array.from({ length: 28 }, (_, i) => i + 1);

export const RULE_KINDS: { value: RuleKind; label: string }[] = [
  { value: "interval", label: t("rule.kindInterval") },
  { value: "daily", label: t("rule.kindDaily") },
  { value: "weekly", label: t("rule.kindWeekly") },
  { value: "monthly", label: t("rule.kindMonthly") },
  { value: "once", label: t("rule.kindOnce") },
  { value: "cron", label: "Cron" },
];

export const WEEKDAYS: { value: Weekday; label: string }[] = [
  { value: 1, label: t("weekday.mon") },
  { value: 2, label: t("weekday.tue") },
  { value: 3, label: t("weekday.wed") },
  { value: 4, label: t("weekday.thu") },
  { value: 5, label: t("weekday.fri") },
  { value: 6, label: t("weekday.sat") },
  { value: 7, label: t("weekday.sun") },
];

const same = (a: Weekday[], b: Weekday[]) => a.length === b.length && b.every((d) => a.includes(d));

export const isEveryDay = (days: Weekday[]) => same(days, EVERY_DAY);
export const isWorkdays = (days: Weekday[]) => same(days, WORKDAYS);

export function kindOf(rule: AnyRule): RuleKind {
  if (rule.kind !== "calendar") return rule.kind;
  if (rule.day_of_month !== null) return "monthly";
  const days = rule.weekdays ?? [];
  return isEveryDay(days) || isWorkdays(days) ? "daily" : "weekly";
}

const pad = (n: number) => String(n).padStart(2, "0");

function tomorrow(at: string): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${at}`;
}

export function ruleOf(kind: RuleKind, from: AnyRule): AnyRule {
  const at = from.kind === "calendar" ? from.at : ["09:00"];
  const days = from.kind === "interval" ? from.weekdays : ((from.kind === "calendar" && from.weekdays) || EVERY_DAY);
  const daily = isEveryDay(days) || isWorkdays(days);
  switch (kind) {
    case "interval":
      return { kind, minutes: 30, start: "09:00", end: "21:00", weekdays: days };
    case "daily":
      return { kind: "calendar", at, weekdays: daily ? days : EVERY_DAY, day_of_month: null };
    case "weekly":
      return { kind: "calendar", at, weekdays: daily ? [1] : days, day_of_month: null };
    case "monthly":
      return { kind: "calendar", at, weekdays: null, day_of_month: 1 };
    case "once":
      return { kind, at: tomorrow(at[0] ?? "09:00") };
    case "cron":
      return { kind, expression: "0 9 * * *" };
  }
}

function daysText(days: Weekday[]): string {
  if (isEveryDay(days)) return t("rule.everyDay");
  if (isWorkdays(days)) return t("rule.workdays");
  const names = WEEKDAYS.filter((d) => days.includes(d.value)).map((d) => d.label);
  return t("rule.onDays", { days: names.join(t("common.listSeparator")) });
}

export function ruleText(rule: AnyRule): string {
  if (rule.kind === "cron") return `Cron ${rule.expression}`;
  if (rule.kind === "once") return t("rule.once", { at: rule.at.replace("T", " ") });
  if (rule.kind === "interval") {
    const { minutes: count, start, end } = rule;
    const days = daysText(rule.weekdays);
    return start === "00:00" && end === "23:59" ? t("rule.intervalAllDay", { count, days }) : t("rule.interval", { count, days, start, end });
  }
  const times = rule.at.join(t("common.listSeparator"));
  return rule.day_of_month === null
    ? t("rule.calendar", { days: daysText(rule.weekdays ?? []), times })
    : t("rule.monthly", { day: rule.day_of_month, times });
}

const LANGUAGE = isChinese() ? "zh-CN" : "en-US";

export function zoneName(timezone: string): string {
  const parts = new Intl.DateTimeFormat(LANGUAGE, { timeZone: timezone, timeZoneName: "long" }).formatToParts();
  return parts.find((p) => p.type === "timeZoneName")?.value ?? timezone;
}

export function atZone(iso: string, timezone: string): string {
  const format = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    weekday: "short",
    hourCycle: "h23",
  });
  const said = Object.fromEntries(format.formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
  const weekday = WEEKDAYS[["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(said.weekday ?? "")];
  return `${said.year}-${said.month}-${said.day} ${weekday?.label ?? ""} ${said.hour}:${said.minute}`;
}

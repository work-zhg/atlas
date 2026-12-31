"use client";

import { errorText, Icon, Rich, useDebounced } from "@atlas/ui";
import { Alert, Button, DatePicker, Input, InputNumber, Segmented, Select, TimePicker } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";

import { type AnyRule, useTaskTimes } from "@/api/scheduled-tasks";
import { t } from "@/i18n";

import {
  atZone,
  DAYS_OF_MONTH,
  EVERY_DAY,
  isEveryDay,
  isWorkdays,
  kindOf,
  RULE_KINDS,
  type RuleKind,
  ruleOf,
  type Weekday,
  WEEKDAYS,
  WORKDAYS,
  zoneName,
} from "./rule";
import styles from "./tasks.module.css";

type Of<K extends AnyRule["kind"]> = Extract<AnyRule, { kind: K }>;
interface Editing<R extends AnyRule> {
  rule: R;
  onChange: (rule: AnyRule) => void;
}

const CLOCK = "HH:mm";
const MOMENT = "YYYY-MM-DDTHH:mm";

function ClockPicker({ value, onChange, label }: { value: string; onChange: (clock: string) => void; label: string }) {
  return (
    <TimePicker
      aria-label={label}
      format={CLOCK}
      allowClear={false}
      needConfirm={false}
      style={{ width: 96 }}
      value={dayjs(value, CLOCK)}
      onChange={(at: Dayjs | null) => at && onChange(at.format(CLOCK))}
    />
  );
}

function WeekdayPicker({ value, onChange }: { value: Weekday[]; onChange: (days: Weekday[]) => void }) {
  const flip = (day: Weekday) => {
    const next = value.includes(day) ? value.filter((d) => d !== day) : [...value, day].sort();
    if (next.length) onChange(next);
  };
  return (
    <span className={styles.weekdays} role="group" aria-label={t("rule.weekdays")}>
      {WEEKDAYS.map((d) => (
        <button key={d.value} type="button" aria-pressed={value.includes(d.value)} onClick={() => flip(d.value)}>
          {d.label}
        </button>
      ))}
    </span>
  );
}

function Clocks({ value, onChange }: { value: string[]; onChange: (at: string[]) => void }) {
  return (
    <>
      {value.map((clock, i) => (
        // eslint-disable-next-line react/no-array-index-key -- 时间可以重复，位置就是身份
        <span key={i} className={styles.clock}>
          <ClockPicker label={t("rule.time")} value={clock} onChange={(next) => onChange(value.map((one, at) => (at === i ? next : one)))} />
          {value.length > 1 && (
            <Button size="small" type="text" aria-label={t("common.remove")} icon={<Icon name="x" size={13} />} onClick={() => onChange(value.filter((_, at) => at !== i))} />
          )}
        </span>
      ))}
      <Button size="small" type="link" icon={<Icon name="plus" size={13} />} onClick={() => onChange([...value, "18:00"])}>
        {t("rule.addTime")}
      </Button>
    </>
  );
}

function DaysSelect({ value, onChange, custom }: { value: Weekday[]; onChange: (days: Weekday[]) => void; custom: boolean }) {
  const [picking, setPicking] = useState(false);
  const known = isEveryDay(value) ? "all" : isWorkdays(value) ? "work" : "custom";
  const options = [
    { value: "all", label: t("rule.kindDaily") },
    { value: "work", label: t("rule.workdaysLong") },
    ...(custom ? [{ value: "custom", label: t("rule.pickWeekdays") }] : []),
  ];
  const shown = picking ? "custom" : known;
  return (
    <>
      <Select
        aria-label={t("rule.weekdays")}
        value={shown}
        options={options}
        style={{ minWidth: 190 }}
        onChange={(to) => {
          setPicking(to === "custom");
          if (to === "all") onChange(EVERY_DAY);
          if (to === "work") onChange(WORKDAYS);
        }}
      />
      {shown === "custom" && <WeekdayPicker value={value} onChange={onChange} />}
    </>
  );
}

function IntervalFields({ rule, onChange }: Editing<Of<"interval">>) {
  return (
    <div className={styles.ruleRow}>
      <Rich>
        {t.rich("rule.editInterval", {
          minutes: (
            <InputNumber
              aria-label={t("rule.minutes")}
              min={1}
              max={1440}
              precision={0}
              style={{ width: 88 }}
              value={rule.minutes}
              onChange={(minutes) => minutes && onChange({ ...rule, minutes })}
            />
          ),
          start: <ClockPicker label={t("rule.start")} value={rule.start} onChange={(start) => onChange({ ...rule, start })} />,
          end: <ClockPicker label={t("rule.end")} value={rule.end} onChange={(end) => onChange({ ...rule, end })} />,
        })}
      </Rich>
      <DaysSelect custom value={rule.weekdays} onChange={(weekdays) => onChange({ ...rule, weekdays })} />
    </div>
  );
}

function CalendarFields({ kind, rule, onChange }: Editing<Of<"calendar">> & { kind: RuleKind }) {
  const weekdays = rule.weekdays ?? EVERY_DAY;
  const onDays = (days: Weekday[]) => onChange({ ...rule, weekdays: days });
  return (
    <div className={styles.ruleRow}>
      {kind === "daily" && <DaysSelect custom={false} value={weekdays} onChange={onDays} />}
      {kind === "weekly" && <WeekdayPicker value={weekdays} onChange={onDays} />}
      {kind === "monthly" && (
        <Select
          aria-label={t("rule.dayOfMonth")}
          style={{ width: 110 }}
          value={rule.day_of_month}
          options={DAYS_OF_MONTH.map((day) => ({ value: day, label: t("rule.dayNumber", { day }) }))}
          onChange={(day_of_month) => onChange({ ...rule, day_of_month })}
        />
      )}
      <Clocks value={rule.at} onChange={(at) => onChange({ ...rule, at })} />
    </div>
  );
}

function Fields({ kind, rule, onChange }: Editing<AnyRule> & { kind: RuleKind }) {
  switch (rule.kind) {
    case "interval":
      return <IntervalFields rule={rule} onChange={onChange} />;
    case "calendar":
      return <CalendarFields kind={kind} rule={rule} onChange={onChange} />;
    case "once":
      return (
        <div className={styles.ruleRow}>
          <DatePicker
            aria-label={t("rule.time")}
            showTime={{ format: CLOCK }}
            format="YYYY-MM-DD HH:mm"
            allowClear={false}
            needConfirm={false}
            value={dayjs(rule.at)}
            disabledDate={(day) => day.isBefore(dayjs().startOf("day"))}
            onChange={(at: Dayjs | null) => at && onChange({ ...rule, at: at.format(MOMENT) })}
          />
        </div>
      );
    case "cron":
      return (
        <div className={styles.ruleRow}>
          <Input
            aria-label={t("rule.cron")}
            style={{ width: 260, fontFamily: "var(--mono)" }}
            value={rule.expression}
            maxLength={100}
            onChange={(e) => onChange({ ...rule, expression: e.target.value })}
          />
          <span className={styles.faint}>{t("rule.cronFields")}</span>
        </div>
      );
  }
}

function Upcoming({ rule, timezone }: { rule: AnyRule; timezone: string | undefined }) {
  const times = useTaskTimes(useDebounced(rule, 300), timezone);
  if (times.isError) return <Alert type="error" showIcon message={errorText(times.error)} />;
  if (!times.data) return null;
  const { next, wrong, timezone: zone } = times.data;
  if (wrong) return <Alert type="error" showIcon message={wrong} />;
  if (!next.length) return <Alert type="warning" showIcon message={t("rule.past")} />;
  return (
    <div className={styles.upcoming}>
      <span className={styles.faint}>{t("rule.upcoming", { zone: zoneName(zone) })}</span>
      {next.map((at) => (
        <span key={at}>{atZone(at, zone)}</span>
      ))}
    </div>
  );
}

export function RuleEditor({ value, timezone, onChange }: { value: AnyRule; timezone: string | undefined; onChange: (rule: AnyRule) => void }) {
  const [kind, setKind] = useState<RuleKind>(() => kindOf(value));
  return (
    <div className={styles.rule}>
      <Segmented<RuleKind>
        value={kind}
        options={RULE_KINDS}
        onChange={(to) => {
          setKind(to);
          onChange(ruleOf(to, value));
        }}
      />
      <Fields kind={kind} rule={value} onChange={onChange} />
      <Upcoming rule={value} timezone={timezone} />
    </div>
  );
}

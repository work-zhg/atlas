"use client";

import type { Condition, Engine, RuleDef, RuleJudgeOut, RuleProblemOut } from "@atlas/api-types/monitoring";
import { Icon } from "@atlas/ui";
import { insertAtCursor, moveToEnd } from "@atlas/views-ui";
import { Button, Card, Input, type InputRef, Select } from "antd";
import { useRef } from "react";

import { t } from "@/i18n";
import { useChoices, useMe } from "@/lib/hooks";
import { HOLDS, LEVELS, problemAt, titleOf, withAnother, withCondition, without } from "@/lib/rule";

import styles from "./biz.module.css";
import { ChannelPick, fixedOnes } from "./ChannelPick";
import { LEVEL } from "./tags";

export interface ConditionsCardProps {
  definition: RuleDef;
  engine: Engine;
  builtin: boolean;
  ran: boolean;
  verdict: RuleJudgeOut | undefined;
  problems: RuleProblemOut[];
  onChange: (next: RuleDef) => void;
}

const WHEN_MOST = 1000;

export function ConditionsCard({ definition, engine, builtin, ran, verdict, problems, onChange }: ConditionsCardProps) {
  const { data: me } = useMe();
  const { data: choices } = useChoices();
  const inputs = useRef<(InputRef | null)[]>([]);
  const entered = useRef<number | null>(null);
  const { conditions, columns } = definition;
  const room = me && conditions.length < me.max_conditions;

  const insert = (name: string) => {
    const el = inputs.current[Math.min(entered.current ?? 0, conditions.length - 1)]?.input;
    if (!el) return;
    if (entered.current === null) moveToEnd(el);
    insertAtCursor(el, name);
  };

  return (
    <Card
      title={t("rule.conditions")}
      extra={
        room && (
          <Button size="small" icon={<Icon name="plus" size={13} />} onClick={() => onChange(withAnother(definition, builtin ? fixedOnes(choices?.data) : []))}>
            {t("condition.add")}
          </Button>
        )
      }
    >
      {ran && columns.length > 0 && (
        <div className={styles.insert}>
          <span className={styles.sub}>{t("condition.insert")}</span>
          {columns.map((c) => (
            <button key={c.name} type="button" title={titleOf(c)} onClick={() => insert(c.name)}>
              {c.name}
            </button>
          ))}
        </div>
      )}
      <div className={styles.conditionList}>
        {conditions.map((condition, i) => {
          const wrongChannels = problemAt(problems, `conditions.${i}.channels`);
          const set = (part: Partial<Condition>) => onChange(withCondition(definition, i, part));
          const bad = problemAt(verdict?.problems ?? [], `conditions.${i}.when`) ?? problemAt(problems, `conditions.${i}.when`);
          const written = condition.when.trim() !== "";
          return (
            <div key={i} className={engine === "promql" ? `${styles.oneCondition} ${styles.held}` : styles.oneCondition}>
              <Input
                ref={(el) => {
                  inputs.current[i] = el;
                }}
                className={styles.when}
                value={condition.when}
                maxLength={WHEN_MOST}
                status={bad && (written || problems.length) ? "error" : undefined}
                placeholder={engine === "promql" ? t("condition.examplePromql") : t("condition.exampleSql")}
                aria-label={t("rule.conditions")}
                onFocus={() => {
                  entered.current = i;
                }}
                onChange={(e) => set({ when: e.target.value })}
              />
              <Reading ran={ran} written={written} bad={bad} said={verdict?.conditions[i]} />
              <ChannelPick value={condition.channels} wrong={!!wrongChannels} keepFixed={builtin} onChange={(channels) => set({ channels })} />
              <Select value={condition.level} aria-label={t("level.title")} onChange={(level) => set({ level })} options={LEVELS.map((value) => ({ value, label: LEVEL[value] }))} />
              {engine === "promql" && (
                <Select
                  value={condition.hold_minutes}
                  aria-label={t("condition.hold")}
                  onChange={(hold_minutes) => set({ hold_minutes })}
                  options={[...new Set([...HOLDS, condition.hold_minutes])].sort((a, b) => a - b).map((value) => ({ value, label: value ? t("condition.heldFor", { count: value }) : t("condition.atOnce") }))}
                />
              )}
              {conditions.length > 1 ? (
                <Button type="text" size="small" icon={<Icon name="x" size={14} />} aria-label={t("condition.remove")} title={t("condition.remove")} onClick={() => onChange(without(definition, i))} />
              ) : (
                <span />
              )}
              {wrongChannels && <div className={styles.wrong}>{wrongChannels}</div>}
            </div>
          );
        })}
      </div>
    </Card>
  );
}

function Reading({ ran, written, bad, said }: { ran: boolean; written: boolean; bad: string | undefined; said: string | undefined }) {
  if (!ran) return <div className={styles.reading}>{t("condition.runFirst")}</div>;
  if (!written) return <div className={styles.reading}>{t("condition.syntax")}</div>;
  if (bad) return <div className={`${styles.reading} ${styles.wrongText}`}>{bad}</div>;
  return <div className={styles.reading}>{said}</div>;
}

"use client";

import { useDebounced } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Form, Input, InputNumber } from "antd";

import { t } from "@/i18n";
import { monitoring, useCan } from "@/lib/api";
import type { Problem } from "@/lib/monitoring";

import styles from "./edit.module.css";
import { type Draft, problemAt, put, type Rule } from "./form";
import { Remove, Wrong } from "./MetricForm";

const OPERATORS = [">", "<", "and", "or", "+", "-", "*", "/", "(", ")"];

export function RuleForm({ draft: d, change, problems }: { draft: Draft; change: (part: Partial<Draft>) => void; problems: Problem[] }) {
  return (
    <div className={styles.stack}>
      {d.rules.map((rule, i) => (
        <One
          key={rule.id}
          rule={rule}
          draft={d}
          problem={problemAt(problems, `rules.${i}`)}
          set={(part) => change({ rules: put(d.rules, i, part) })}
          remove={d.rules.length > 1 ? () => change({ rules: put(d.rules, i) }) : undefined}
        />
      ))}
      <Wrong>{problemAt(problems, "rules")}</Wrong>
    </div>
  );
}

function useCheck(expression: string, values: Draft["values"]) {
  const { own } = useCan();
  const body = useDebounced(JSON.stringify({ expression, values }), 400);
  return useQuery({
    queryKey: ["check", body],
    queryFn: () => monitoring.post("/monitoring/check", JSON.parse(body) as { expression: string; values: Draft["values"] }),
    enabled: own && !!expression.trim(),
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

function One({ rule, draft, problem, set, remove }: { rule: Rule; draft: Draft; problem: string; set: (part: Partial<Rule>) => void; remove?: () => void }) {
  const { own } = useCan();
  const check = useCheck(rule.expression, draft.values);
  const said = rule.expression.trim() ? check.data : undefined;
  const wrong = said?.error || problem;
  const append = (word: string) => set({ expression: `${rule.expression.trimEnd()} ${word} `.trimStart() });
  const late = draft.source === "sql" && rule.hold_minutes > 0 && rule.hold_minutes < draft.every_minutes;
  return (
    <div className={styles.card}>
      <div className={styles.rule}>
        <Form.Item label={t("condition.name")} required>
          <Input aria-label={t("condition.name")} value={rule.name} maxLength={60} placeholder={t("condition.nameExample")} onChange={(e) => set({ name: e.target.value })} />
        </Form.Item>
        <Form.Item label={t("alert.lasted")} tooltip={t("condition.holdNote")}>
          <InputNumber aria-label={t("alert.lasted")} min={0} max={1440} precision={0} suffix={t("condition.minutes")} style={{ width: "100%" }} value={rule.hold_minutes} onChange={(v) => set({ hold_minutes: v ?? 0 })} />
        </Form.Item>
        {remove && <Remove label={t("condition.remove")} onClick={remove} />}
      </div>
      <Form.Item
        label={t("condition.expression")}
        required
        className={styles.last}
        validateStatus={wrong ? "error" : late ? "warning" : undefined}
        help={wrong || (late ? t("condition.holdTooShort", { minutes: draft.every_minutes }) : said?.text)}
      >
        <Input
          className={styles.code}
          aria-label={t("condition.expression")}
          value={rule.expression}
          spellCheck={false}
          maxLength={1000}
          placeholder={`${draft.values[0]?.column || "model_cost"} > 8000`}
          onChange={(e) => set({ expression: e.target.value })}
        />
        {own && (
          <div className={styles.words}>
            {draft.values
              .filter((v) => v.column)
              .map((v) => (
                <button key={v.column} type="button" className={styles.column} onClick={() => append(v.column)}>
                  {v.name || v.column}
                </button>
              ))}
            {OPERATORS.map((word) => (
              <button key={word} type="button" onClick={() => append(word)}>
                {word}
              </button>
            ))}
          </div>
        )}
      </Form.Item>
    </div>
  );
}

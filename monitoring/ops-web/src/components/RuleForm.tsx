"use client";

import { useDebounced } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Form, Input, InputNumber } from "antd";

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
        <Form.Item label="条件名称" required>
          <Input aria-label="条件名称" value={rule.name} maxLength={60} placeholder="例如：费用超限" onChange={(e) => set({ name: e.target.value })} />
        </Form.Item>
        <Form.Item label="持续时间" tooltip="持续满足条件达到该时间后触发，0 为立即触发">
          <InputNumber aria-label="持续时间" min={0} max={1440} precision={0} suffix="分钟" style={{ width: "100%" }} value={rule.hold_minutes} onChange={(v) => set({ hold_minutes: v ?? 0 })} />
        </Form.Item>
        {remove && <Remove label="删除条件" onClick={remove} />}
      </div>
      <Form.Item
        label="表达式"
        required
        className={styles.last}
        validateStatus={wrong ? "error" : late ? "warning" : undefined}
        help={wrong || (late ? `持续时间小于执行周期（${draft.every_minutes} 分钟），将按执行周期判断` : said?.text)}
      >
        <Input
          className={styles.code}
          aria-label="表达式"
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

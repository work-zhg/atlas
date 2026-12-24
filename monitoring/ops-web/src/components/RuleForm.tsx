"use client";

import { useDebounced } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Input, InputNumber } from "antd";

import { useMonitoring, type Preview, type Problem } from "@/lib/monitoring";

import { newRule, problemAt, put, type Draft, type Rule } from "./form";
import { Add, Remove, Wrong } from "./MetricForm";
import styles from "./edit.module.css";

const WORDS: [string, string][] = [
  [">", ">"],
  ["<", "<"],
  ["and", "and 且"],
  ["or", "or 或"],
  ["/", "/"],
  ["*", "*"],
  ["+", "+"],
  ["-", "-"],
  ["(", "("],
  [")", ")"],
];

/** 第二块：多少算超。每条规则单独判断 */
export function RuleForm({ draft: d, change, result, problems }: { draft: Draft; change: (part: Partial<Draft>) => void; result: Preview | null; problems: Problem[] }) {
  return (
    <div className={styles.form}>
      {d.rules.map((rule, i) => (
        <One
          key={rule.id}
          rule={rule}
          draft={d}
          firing={result?.rules.find((r) => r.rule_id === rule.id)}
          problem={problemAt(problems, `rules.${i}`)}
          set={(part) => change({ rules: put(d.rules, i, part) })}
          remove={d.rules.length > 1 ? () => change({ rules: put(d.rules, i) }) : undefined}
        />
      ))}
      <div>
        <Add onClick={() => change({ rules: [...d.rules, newRule()] })}>加规则</Add>
      </div>
    </div>
  );
}

/** 边写边问后端：翻成中文给人看，写错了说错在哪 */
function useCheck(expression: string, values: Draft["values"]) {
  const { api, owner } = useMonitoring();
  const body = useDebounced(JSON.stringify({ expression, values }), 400);
  return useQuery({
    queryKey: ["check", body],
    queryFn: () => api!.post("/monitoring/check", JSON.parse(body) as { expression: string; values: Draft["values"] }),
    enabled: !!api && owner && !!expression.trim(),
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

function One({
  rule,
  draft,
  firing,
  problem,
  set,
  remove,
}: {
  rule: Rule;
  draft: Draft;
  firing: Preview["rules"][number] | undefined;
  problem: string;
  set: (part: Partial<Rule>) => void;
  remove?: () => void;
}) {
  const check = useCheck(rule.expression, draft.values);
  const said = rule.expression.trim() ? check.data : undefined;
  const append = (word: string) => set({ expression: `${rule.expression.trimEnd()} ${word} `.trimStart() });
  return (
    <div className={styles.card}>
      <div className={styles.line}>
        <Input aria-label="规则名称" value={rule.name} maxLength={60} placeholder="规则名称，如 费用偏高" style={{ flex: 1 }} onChange={(e) => set({ name: e.target.value })} />
        <span className="ops-nw">持续</span>
        <InputNumber aria-label="持续几分钟" min={0} max={1440} precision={0} value={rule.hold_minutes} style={{ width: 80 }} onChange={(v) => set({ hold_minutes: v ?? 0 })} />
        <span className="ops-nw">分钟</span>
        {remove && <Remove label="删除这条规则" onClick={remove} />}
      </div>
      <Input
        className={styles.code}
        aria-label="触发条件"
        value={rule.expression}
        spellCheck={false}
        maxLength={1000}
        status={said?.error || problem ? "error" : undefined}
        placeholder={`如 ${draft.values[0]?.column || "model_cost"} > 8000`}
        onChange={(e) => set({ expression: e.target.value })}
      />
      <div className={styles.words}>
        {draft.values
          .filter((v) => v.column)
          .map((v) => (
            <button key={v.column} type="button" className={styles.column} onClick={() => append(v.column)}>
              {v.name || v.column}
            </button>
          ))}
        {WORDS.map(([word, label]) => (
          <button key={word} type="button" onClick={() => append(word)}>
            {label}
          </button>
        ))}
      </div>
      {said?.error || problem ? (
        <Wrong>{said?.error || problem}</Wrong>
      ) : (
        said && (
          <div className="ops-sub">
            {said.text}，{rule.hold_minutes ? `连着 ${rule.hold_minutes} 分钟才触发` : "一超就触发"}
            {firing && !firing.error && `。试运行：现在 ${firing.firing.length} 个满足`}
            {firing?.past_week != null && `，过去 7 天会触发 ${firing.past_week} 次`}
          </div>
        )
      )}
      {draft.source === "sql" && rule.hold_minutes > 0 && rule.hold_minutes < draft.every_minutes && (
        <div className="ops-sub">持续时间比查询间隔（{draft.every_minutes} 分钟）短，期间没有新的数，只会晚 {rule.hold_minutes} 分钟通知。想确认得快一点，把间隔调短</div>
      )}
    </div>
  );
}

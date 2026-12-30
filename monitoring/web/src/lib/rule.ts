import type { Level, MeOut, MetricOut, RuleDef, RuleProblemOut, Threshold } from "@atlas/api-types/monitoring";

export type Category = MeOut["categories"][number];

export const LEVELS: Level[] = ["warning", "critical"];

export function blank(metric: string): RuleDef {
  return {
    name: "",
    metric,
    span: "month",
    group: "",
    within: "",
    only: [],
    levels: [{ level: "warning", op: "above", value: null, channels: [] }],
    remind: "daily",
    window: "daytime",
    tell_recovery: true,
  };
}

export function withMetric(rule: RuleDef, metric: MetricOut): RuleDef {
  const has = (key: string) => metric.dimensions.some((d) => d.key === key);
  const keeps = has(rule.within);
  return { ...rule, metric: metric.key, group: has(rule.group) ? rule.group : "", within: keeps ? rule.within : "", only: keeps ? rule.only : [] };
}

export function withLevel(rule: RuleDef, at: number, change: Partial<Threshold>): RuleDef {
  return { ...rule, levels: rule.levels.map((level, i) => (i === at ? { ...level, ...change } : level)) };
}

export function withAnother(rule: RuleDef): RuleDef {
  const [first] = rule.levels;
  const level = LEVELS.find((one) => rule.levels.every((held) => held.level !== one));
  if (!first || !level) return rule;
  return { ...rule, levels: [...rule.levels, { level, op: first.op, value: null, channels: first.channels }] };
}

export const without = (rule: RuleDef, at: number): RuleDef => ({ ...rule, levels: rule.levels.filter((_, i) => i !== at) });

export const subjectOf = ({ metric, span, group, within, only }: RuleDef) => JSON.stringify([metric, span, group, within, only.map((p) => p.key)]);

export const problemAt = (problems: RuleProblemOut[], field: string) => problems.find((p) => p.field === field)?.message;

export function problemsOf(details: Record<string, unknown>): RuleProblemOut[] {
  return Array.isArray(details.problems) ? (details.problems as RuleProblemOut[]) : [];
}

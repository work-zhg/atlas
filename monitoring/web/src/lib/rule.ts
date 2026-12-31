import type { Column, Condition, Engine, Level, RuleDef, RuleProblemOut, RuleRunOut, ViewOut } from "@atlas/api-types/monitoring";
import { locale, SOURCE_LOCALE } from "@atlas/web-core";

export const LEVELS: Level[] = ["warning", "critical"];
export const HOLDS = [0, 1, 2, 3, 5, 10, 15, 30];

const EMPTY: Condition = { when: "", level: "warning", channels: [], hold_minutes: 0 };
const NAMED = /_name$/;

export function blank(engine: Engine, query: string): RuleDef {
  return { name: "", query, columns: [], conditions: [EMPTY], remind: "daily", window: engine === "sql" ? "daytime" : "anytime", tell_recovery: true };
}

export function startSql(view: Pick<ViewOut, "name" | "every" | "date_column" | "columns">): string {
  const numbers = view.columns.filter((c) => c.type === "number");
  const number = (numbers.find((c) => c.name === "cost") ?? numbers[0])?.name;
  const text = view.columns.find((c) => c.type === "text" && NAMED.test(c.name))?.name;
  const day = view.every === "day" ? "DATE_SUB(CURDATE(), INTERVAL 1 DAY)" : "CURDATE()";
  const shown = [text, number ? `SUM(${number}) AS ${number}` : "COUNT(*) AS rows_found"].filter(Boolean).join(",\n       ");
  const query = `SELECT ${shown}\nFROM ${view.name}\nWHERE ${view.date_column} = ${day}`;
  return text ? `${query}\nGROUP BY ${text}` : query;
}

export function withCondition(rule: RuleDef, at: number, change: Partial<Condition>): RuleDef {
  return { ...rule, conditions: rule.conditions.map((one, i) => (i === at ? { ...one, ...change } : one)) };
}

export function withAnother(rule: RuleDef, channels: string[]): RuleDef {
  const level = rule.conditions.some((one) => one.level === "critical") ? "warning" : "critical";
  return { ...rule, conditions: [...rule.conditions, { ...EMPTY, level, channels }] };
}

export const without = (rule: RuleDef, at: number): RuleDef => ({ ...rule, conditions: rule.conditions.filter((_, i) => i !== at) });

export function withColumns(rule: RuleDef, { columns, rows }: Pick<RuleRunOut, "columns" | "rows">): RuleDef {
  const held = new Map(rule.columns.map((c) => [c.name, c]));
  const seen = columns.map((c) => {
    const was = held.get(c.name);
    return was ? { ...c, title: was.title, unit: was.unit } : c;
  });
  const names = new Set(columns.map((c) => c.name));
  return { ...rule, columns: rows.length ? seen : [...seen, ...rule.columns.filter((c) => !names.has(c.name))] };
}

export function withColumn(rule: RuleDef, name: string, change: Pick<Partial<Column>, "title" | "unit">): RuleDef {
  return { ...rule, columns: rule.columns.map((c) => (c.name === name ? { ...c, ...change } : c)) };
}

export function fingerprint(rule: RuleDef): string {
  const named = rule.columns.filter((c) => c.title !== null || c.unit !== null).map((c) => [c.name, c.title, c.unit]);
  return JSON.stringify([rule, named.sort()], (key, value: unknown) => (key === "columns" ? undefined : value));
}

const spoken = (said: Record<string, string>) => said[locale()] ?? said[SOURCE_LOCALE] ?? "";

export const givenTitle = (c: Column) => spoken(c.titles);
export const titleOf = (c: Column) => c.title || spoken(c.titles) || c.name;
export const unitOf = (c: Column) => c.unit ?? spoken(c.units);

export function hitsFirst(levels: (Level | null)[]): number[] {
  const all = levels.map((_, i) => i);
  return [...all.filter((i) => levels[i]), ...all.filter((i) => !levels[i])];
}

export const problemAt = (problems: RuleProblemOut[], field: string) => problems.find((p) => p.field === field)?.message;

export function problemsOf(details: Record<string, unknown>): RuleProblemOut[] {
  return Array.isArray(details.problems) ? (details.problems as RuleProblemOut[]) : [];
}

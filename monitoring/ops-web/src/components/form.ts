import type { Definition, Problem } from "@/lib/monitoring";

/** 编辑中的一条配置：接口里可以不给的，这里都有 */
export type Draft = Required<Definition>;
export type Dimension = Required<Draft["dimensions"][number]>;
export type Value = Required<Draft["values"][number]>;
export type Rule = Required<Draft["rules"][number]>;
export type Route = Required<Draft["routes"][number]>;

/** 规则的编号：这条配置里不重复就行，改名字、改条件都不变 */
const ruleId = () => `r${Math.random().toString(36).slice(2, 10)}`;

export const newDimension = (column = ""): Dimension => ({ column, name: "" });
export const newValue = (column = ""): Value => ({ column, name: "", unit: "" });
export const newRule = (): Rule => ({ id: ruleId(), name: "", expression: "", hold_minutes: 0 });
export const newRoute = (): Route => ({ rules: [], dimension: "", equals: "", channel_uuid: null, level: "warning", repeat: "daily", hours: "day" });

export const blank = (source: Draft["source"]): Draft => ({
  name: "",
  source,
  query: "",
  every_minutes: 5,
  dimensions: [],
  values: source === "promql" ? [newValue("value")] : [],
  rules: [newRule()],
  routes: [newRoute()],
});

export const filled = (d: Definition): Draft => ({
  ...blank(d.source ?? "promql"),
  ...d,
  dimensions: (d.dimensions ?? []).map((x) => ({ ...newDimension(), ...x })),
  values: (d.values ?? []).map((x) => ({ ...newValue(), ...x })),
  rules: (d.rules ?? []).map((x) => ({ ...newRule(), ...x })),
  routes: (d.routes ?? []).map((x) => ({ ...newRoute(), ...x })),
});

/** 第 i 项换掉几个字段；不给 change 就是删掉 */
export function put<T>(list: T[], i: number, change?: Partial<T>): T[] {
  return change ? list.map((x, at) => (at === i ? { ...x, ...change } : x)) : list.filter((_, at) => at !== i);
}

export const problemAt = (problems: Problem[], field: string) =>
  problems
    .filter((p) => p.field === field)
    .map((p) => p.message)
    .join("；");

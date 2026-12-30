import type { MetricOut } from "@atlas/api-types/monitoring";
import { expect, it } from "vitest";

import { blank, problemAt, problemsOf, subjectOf, withAnother, withLevel, withMetric, without } from "./rule";

const metric = (key: string, ...dimensions: string[]): MetricOut => ({
  key,
  category: "cost",
  title: key,
  unit: "",
  digits: 0,
  dimensions: dimensions.map((d) => ({ key: d, title: d })),
});

const byDept = { ...blank("model_cost"), group: "dept", within: "model", only: [{ key: "m1", name: "m1" }] };

it("换指标时，新指标没有的分组和筛选去掉，有的留着", () => {
  expect(withMetric(byDept, metric("calls", "dept"))).toMatchObject({ metric: "calls", group: "dept", within: "", only: [] });
  expect(withMetric(byDept, metric("calls", "model"))).toMatchObject({ group: "", within: "model", only: byDept.only });
});

it("加一档时用没用过的级别，通知对象照第一档", () => {
  const first = withLevel(blank("model_cost"), 0, { level: "critical", op: "below", value: 5, channels: ["c1"] });
  const two = withAnother(first);
  expect(two.levels[1]).toEqual({ level: "warning", op: "below", value: null, channels: ["c1"] });
  expect(withAnother(two)).toBe(two);
  expect(without(two, 0).levels).toEqual([two.levels[1]]);
});

it("改名称、数值、通知对象，看的还是同一批对象", () => {
  expect(subjectOf(withLevel({ ...byDept, name: "改名" }, 0, { value: 1 }))).toBe(subjectOf(byDept));
  expect(subjectOf({ ...byDept, span: "day" })).not.toBe(subjectOf(byDept));
});

it("从错误详情里取出每个字段的问题", () => {
  const found = problemsOf({ problems: [{ field: "name", message: "请填写" }] });
  expect(problemAt(found, "name")).toBe("请填写");
  expect(problemAt(found, "only")).toBeUndefined();
  expect(problemsOf({})).toEqual([]);
});

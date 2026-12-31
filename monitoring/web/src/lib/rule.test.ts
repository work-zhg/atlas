import type { Column, RuleDef, ViewOut } from "@atlas/api-types/monitoring";
import { describe, expect, it } from "vitest";

import { blank, fingerprint, hitsFirst, problemAt, problemsOf, startSql, titleOf, unitOf, withAnother, withColumn, withColumns, withCondition, without } from "./rule";
import { samplesFor, withSample } from "./samples";

const column = (name: string, more: Partial<Column> = {}): Column => ({ name, kind: "number", title: null, unit: null, titles: {}, units: {}, ...more });

const view: Pick<ViewOut, "name" | "every" | "date_column" | "columns"> = {
  name: "dws_model_usage_day",
  every: "day",
  date_column: "biz_date",
  columns: [
    { name: "tenant_uuid", type: "text", title: "", unit: "" },
    { name: "biz_date", type: "date", title: "", unit: "" },
    { name: "dept_name", type: "text", title: "", unit: "" },
    { name: "call_count", type: "number", title: "", unit: "" },
    { name: "cost", type: "number", title: "", unit: "" },
  ],
};

describe("startSql", () => {
  it("每天更新的视图看昨天，按第一个名称分组", () => {
    expect(startSql(view)).toBe(
      "SELECT dept_name,\n       SUM(cost) AS cost\nFROM dws_model_usage_day\nWHERE biz_date = DATE_SUB(CURDATE(), INTERVAL 1 DAY)\nGROUP BY dept_name",
    );
  });

  it("几分钟更新一次的视图看今天", () => {
    expect(startSql({ ...view, every: "minutes" })).toContain("WHERE biz_date = CURDATE()\n");
  });

  it("没有数字、没有名称也写得出来", () => {
    expect(startSql({ ...view, columns: [] })).toBe("SELECT COUNT(*) AS rows_found\nFROM dws_model_usage_day\nWHERE biz_date = DATE_SUB(CURDATE(), INTERVAL 1 DAY)");
  });
});

describe("条件", () => {
  const first = withCondition(blank("sql", ""), 0, { when: "cost > 5", channels: ["c1"] });

  it("再加一个时换一个级别", () => {
    const two = withAnother(first, []);
    expect(two.conditions[1]).toEqual({ when: "", level: "critical", channels: [], hold_minutes: 0 });
    expect(withAnother(two, ["ops"]).conditions[2]).toMatchObject({ level: "warning", channels: ["ops"] });
    expect(without(two, 0).conditions).toEqual([two.conditions[1]]);
  });

  it("监控指标的规则全天通知", () => {
    expect(blank("promql", "up").window).toBe("anytime");
    expect(first.window).toBe("daytime");
  });
});

describe("结果列", () => {
  const rule: RuleDef = { ...blank("sql", ""), columns: [column("cost", { title: "费用", unit: "" }), column("gone")] };

  const found = [column("cost", { titles: { "zh-CN": "模型费用" }, units: { "zh-CN": "元" } }), column("users")];

  it("重新运行以后留着改过的名称和单位，没有了的列去掉", () => {
    const next = withColumns(rule, { columns: found, rows: [{ cost: 1, users: 2 }] });
    expect(next.columns.map((c) => c.name)).toEqual(["cost", "users"]);
    expect(next.columns.map((c) => [titleOf(c), unitOf(c)])).toEqual([
      ["费用", ""],
      ["users", ""],
    ]);
  });

  it("一行都没有时，原来的列留着，条件里还能用", () => {
    expect(withColumns(rule, { columns: found, rows: [] }).columns.map((c) => c.name)).toEqual(["cost", "users", "gone"]);
  });

  it("只有名称、单位改过才算改了", () => {
    const next = withColumns(rule, { columns: found, rows: [{}] });
    expect(fingerprint(next)).toBe(fingerprint(rule));
    expect(fingerprint(withColumn(next, "users", { title: "人数" }))).not.toBe(fingerprint(rule));
    expect(fingerprint({ ...next, query: "SELECT 1" })).not.toBe(fingerprint(rule));
  });

  it("没改过的用视图里写的", () => {
    const c = column("cost", { titles: { "zh-CN": "模型费用" }, units: { "zh-CN": "元" } });
    expect([titleOf(c), unitOf(c)]).toEqual(["模型费用", "元"]);
    expect(withColumn(rule, "cost", { title: null }).columns[0]?.title).toBeNull();
  });
});

it("达到条件的行排在前面，其余顺序不变", () => {
  expect(hitsFirst([null, "warning", null, "critical"])).toEqual([1, 3, 0, 2]);
});

it("从错误详情里取出每个字段的问题", () => {
  const found = problemsOf({ problems: [{ field: "name", message: "请填写" }] });
  expect(problemAt(found, "name")).toBe("请填写");
  expect(problemAt(found, "query")).toBeUndefined();
  expect(problemsOf({})).toEqual([]);
});

describe("示例", () => {
  it("只列用得到的视图的", () => {
    expect(samplesFor("sql", [])).toEqual([]);
    expect(samplesFor("sql", ["dwd_model_call"]).every((s) => s.query.includes("FROM dwd_model_call"))).toBe(true);
    expect(samplesFor("promql", []).length).toBeGreaterThan(0);
  });

  it("用了以后留着已经填的名称、级别和通知对象", () => {
    const [sample] = samplesFor("sql", ["dws_tenant_usage_day"]);
    const rule = withCondition({ ...blank("sql", ""), name: "我的规则" }, 0, { level: "critical", channels: ["c1"] });
    const next = withSample(rule, sample!);
    expect(next.name).toBe("我的规则");
    expect(next.conditions).toEqual([{ when: sample!.when, level: "critical", channels: ["c1"], hold_minutes: 0 }]);
    expect(withSample(blank("sql", ""), sample!).name).toBe(sample!.title);
  });
});

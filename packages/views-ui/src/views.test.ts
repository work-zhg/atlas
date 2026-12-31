import { describe, expect, it } from "vitest";

import type { DataView } from "./api";
import { isLocked, lastDays, matches } from "./views";

const view: DataView = {
  name: "dws_model_usage_day",
  title: "模型用量日汇总",
  about: "",
  kind: "tenant",
  every: "day",
  date_column: "biz_date",
  readable: true,
  level: "READ",
  owners: [],
  data_until: null,
  late: false,
  columns: [{ name: "cost", type: "number", title: "费用", unit: "元" }],
};

describe("lastDays", () => {
  it("数据截至零点，最后一天是前一天", () => {
    expect(lastDays("2026-12-30T00:00:00+08:00", 2)).toEqual(["2026-12-29", "2026-12-28"]);
  });

  it("数据截至当天下午，最后一天是当天；跨月也对", () => {
    expect(lastDays("2027-01-01T14:27:00+08:00", 2)).toEqual(["2027-01-01", "2026-12-31"]);
  });
});

it("按名称、字段搜数据视图，几个词都要有", () => {
  expect(matches(view, "用量 COST")).toBe(true);
  expect(matches(view, "费用 user")).toBe(false);
  expect(matches(view, "")).toBe(true);
});

it("只有企业视图的企业编号是锁住的", () => {
  expect(isLocked(view, "tenant_uuid")).toBe(true);
  expect(isLocked(view, "cost")).toBe(false);
  expect(isLocked({ kind: "platform" }, "tenant_uuid")).toBe(false);
});

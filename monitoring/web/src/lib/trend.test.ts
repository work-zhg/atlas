import { describe, expect, it } from "vitest";

import { axis, labelled, line, reached, slots } from "./trend";

describe("axis", () => {
  it("从 0 开始，取整步长，最多五格", () => {
    expect(axis([10149.53, 10000]).ticks).toEqual([0, 2500, 5000, 7500, 10000, 12500]);
    expect(axis([23.6, 20]).ticks).toEqual([0, 10, 20, 30]);
  });

  it("全是 0 也画得出来", () => {
    const { low, high } = axis([0, 0]);
    expect(low).toBe(0);
    expect(high).toBeGreaterThan(0);
  });

  it("有负数时 0 不在最下面", () => {
    const { low, ticks } = axis([-30, 50]);
    expect(low).toBeLessThanOrEqual(-30);
    expect(ticks).toContain(0);
  });

  it("小数的刻度没有多余的尾数", () => {
    expect(axis([0.29]).ticks.every((v) => String(v).length <= 5)).toBe(true);
  });
});

describe("slots", () => {
  it("本月按几号对齐上月，没到的日子留空", () => {
    const found = slots("month", [{ day: "2026-02-01", value: 1 }, { day: "2026-02-02", value: 3 }], [{ day: "2026-01-02", value: 2 }, { day: "2026-01-31", value: 9 }]);
    expect(found).toHaveLength(31);
    expect(found[1]).toEqual({ day: "2026-02-02", label: "2", now: 3, before: 2 });
    expect(found[30]).toMatchObject({ now: null, before: 9 });
  });

  it("上月比本月短，按本月的天数画", () => {
    expect(slots("month", [{ day: "2026-03-01", value: 1 }], [{ day: "2026-02-28", value: 2 }])).toHaveLength(31);
  });

  it("按天看的只有一条线", () => {
    expect(slots("day", [{ day: "2026-12-29", value: null }], [])).toEqual([{ day: "2026-12-29", label: "12-29", now: null, before: null }]);
  });

  it("没有数时是空的", () => {
    expect(slots("month", [], [])).toEqual([]);
  });
});

it("月度标 1 号和 5 的倍数，按天的从最后一天往前数", () => {
  expect(labelled("month", 31, false)).toEqual([0, 4, 9, 14, 19, 24, 29]);
  expect(labelled("day", 30, true)).toEqual([9, 19, 29]);
});

it("没有数的那天断开，不连过去", () => {
  expect(line([1, null, 2, 3], (i) => i, (v) => v)).toBe("M0.0,1.0M2.0,2.0L3.0,3.0");
});

it("等于不算达到", () => {
  expect(reached({ op: "above", value: 10 }, 10)).toBe(false);
  expect(reached({ op: "above", value: 10 }, 10.01)).toBe(true);
  expect(reached({ op: "below", value: 10 }, 9)).toBe(true);
  expect(reached({ op: "below", value: 10 }, null)).toBe(false);
});

import { describe, expect, it } from "vitest";

import { axis, line, moment, nearest, timeTicks } from "./trend";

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

const at = (day: number, hour = 0, minute = 0) => new Date(2026, 11, day, hour, minute).getTime();

describe("timeTicks", () => {
  it("两天以内标到点，零点写日期", () => {
    expect(timeTicks(at(29, 14, 27), at(31, 14, 27), 8).map((x) => x.label)).toEqual(["18:00", "12-30", "06:00", "12:00", "18:00", "12-31", "06:00", "12:00"]);
  });

  it("十几天的只标日期", () => {
    expect(timeTicks(at(1), at(11), 5).map((x) => x.label)).toEqual(["12-01", "12-03", "12-05", "12-07", "12-09", "12-11"]);
  });

  it("很长的也不会超过太多", () => {
    expect(timeTicks(at(1), at(1) + 400 * 86_400_000, 6).length).toBeLessThanOrEqual(8);
  });
});

describe("line", () => {
  const points = [0, 1, 4, 5].map((n) => ({ at: n, value: n }));

  it("中间缺了几个点就断开", () => {
    expect(line(points, (x) => x, (v) => v, 1)).toBe("M0.0,0.0L1.0,1.0M4.0,4.0L5.0,5.0");
  });

  it("不是等间隔记的连着画", () => {
    expect(line(points, (x) => x, (v) => v)).toBe("M0.0,0.0L1.0,1.0L4.0,4.0L5.0,5.0");
  });

  it("找最近的一个点", () => {
    expect(nearest(points, 3)).toBe(2);
  });
});

it("时刻写到分钟", () => {
  expect(moment(at(9, 8, 5))).toBe("12-09 08:05");
});

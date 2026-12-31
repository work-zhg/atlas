import { describe, expect, it } from "vitest";

import { amount, monthDay } from "./format";

describe("amount", () => {
  it.each([
    [10149.53, "元", "10,149.53 元"],
    [23.6, "%", "23.6%"],
    [0.25, "", "0.25"],
    [-0.00001, "次", "0 次"],
  ])("%s %s → %s", (value, unit, said) => {
    expect(amount(value, unit)).toBe(said);
  });
});

it("只写月和日", () => {
  expect(monthDay("2026-12-29")).toBe("12-29");
});

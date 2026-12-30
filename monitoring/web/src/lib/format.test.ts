import { describe, expect, it } from "vitest";

import { amount, monthDay } from "./format";

describe("amount", () => {
  it.each([
    [10149.53, "元", 2, "10,149.53 元"],
    [10000, "元", 0, "10,000 元"],
    [4582.2, "元", 2, "4,582.20 元"],
    [23.6, "%", 1, "23.6%"],
    [0.25, "", 0, "0.25"],
    [-0.00001, "次", 0, "0 次"],
  ])("%s %s %s → %s", (value, unit, digits, said) => {
    expect(amount(value, unit, digits)).toBe(said);
  });
});

it("只写月和日", () => {
  expect(monthDay("2026-12-29")).toBe("12-29");
});

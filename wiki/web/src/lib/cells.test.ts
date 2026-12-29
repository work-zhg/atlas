import { expect, it } from "vitest";

import { cellAt, columnName, columnWidths, isNumber, rangeName, rangeOf, rangeText } from "./cells";

it("列名和 Excel 一样", () => {
  expect([0, 25, 26, 51, 52, 701, 702].map(columnName)).toEqual(["A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"]);
});

it.each([
  ["A1", 0, 0],
  ["B12", 11, 1],
  ["AA3", 2, 26],
])("单元格名称对应的行列：%s", (name, r, c) => {
  expect(cellAt(name)).toEqual({ r, c });
});

it("从哪个角开始选都一样", () => {
  const range = rangeOf({ r: 3, c: 1 }, { r: 1, c: 1 });
  expect(rangeName(range)).toBe("B2:B4");
  expect(rangeName(rangeOf({ r: 0, c: 0 }, { r: 0, c: 0 }))).toBe("A1");
});

it("选中的内容，短的行补空", () => {
  expect(rangeText([["a", "b"], ["c"]], { r1: 0, c1: 0, r2: 1, c2: 1 })).toBe("a\tb\nc\t");
});

it.each([["1,234.50", true], ["-3%", true], ["¥86", true], ["12 月", false], ["", false], ["2026-12-28", false]])("数字靠右：%s", (text, yes) => {
  expect(isNumber(text)).toBe(yes);
});

it("列宽跟着内容，有上下限", () => {
  const [short, chinese, long] = columnWidths([["a", "退款金额合计元", "x".repeat(500)]], 3);
  expect(short).toBe(72);
  expect(chinese).toBe(129);
  expect(long).toBe(320);
});

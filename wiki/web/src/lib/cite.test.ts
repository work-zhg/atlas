import { expect, it } from "vitest";

import { placeOf, rowWith } from "./cite";

const cut = (texts: string[], quote: string) => {
  const found = placeOf(texts, quote);
  return found && [found.start, found.end].map(({ index, offset }) => [index, offset]);
};

it("原文跨了几段文字，也能找到", () => {
  expect(cut(["单次最多导出 ", "5 万行", "，超过请分批"], "最多导出 **5 万行**，超过")).toEqual([
    [0, 2],
    [2, 3],
  ]);
});

it("原文里的列表符号、链接、表格竖线不影响", () => {
  expect(cut(["见退款规则"], "- 见[退款规则](a.md)")).toEqual([
    [0, 0],
    [0, 5],
  ]);
  expect(cut(["12 月", "3"], "| 12 月 | 3 |")).toEqual([
    [0, 0],
    [1, 1],
  ]);
});

it("找不到、什么都没写", () => {
  expect([cut(["一二三"], "四"), cut(["一"], " | ")]).toEqual([null, null]);
});

it("表格里找到是哪个工作表的哪一行", () => {
  const sheets = [
    { name: "11 月", rows: [["日期", "数量"]], truncated: false },
    { name: "12 月", rows: [["日期", "数量"], ["12-01", "5 万"]], truncated: false },
  ];
  expect(rowWith(sheets, "12-01\t5 万")).toEqual({ sheet: 1, row: 1 });
  expect(rowWith(sheets, "没有")).toBeNull();
});

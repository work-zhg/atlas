import { describe, expect, it } from "vitest";

import { type QueryLanguage, tokens } from "./tokens";

const said = (language: QueryLanguage, text: string) =>
  tokens(language, text)
    .filter((one) => one.kind !== "plain")
    .map((one) => `${one.kind}:${one.text}`);

describe("SQL", () => {
  it("分出关键字、函数、文本、数字", () => {
    expect(said("sql", "SELECT SUM(cost) AS cost FROM t WHERE status <> 'ok' LIMIT 10")).toEqual([
      "keyword:SELECT",
      "call:SUM",
      "keyword:AS",
      "keyword:FROM",
      "keyword:WHERE",
      "string:'ok'",
      "keyword:LIMIT",
      "number:10",
    ]);
  });

  it("文本和注释里面的关键字不算", () => {
    expect(said("sql", "'it''s FROM' -- WHERE\n/* AND */ x")).toEqual(["string:'it''s FROM'", "comment:-- WHERE", "comment:/* AND */"]);
  });

  it("没写完的文本一直算到结尾", () => {
    expect(said("sql", "WHERE a = 'x AND b")).toEqual(["keyword:WHERE", "string:'x AND b"]);
  });

  it("字段名里带关键字的不拆开", () => {
    expect(said("sql", "order_count, by_day")).toEqual([]);
  });
});

describe("PromQL", () => {
  it("分出函数、分组、标签值、时长", () => {
    expect(said("promql", 'sum by (service) (rate(x{status=~"5.."}[5m])) > 1.5')).toEqual([
      "call:sum",
      "keyword:by",
      "call:rate",
      'string:"5.."',
      "number:5m",
      "number:1.5",
    ]);
  });
});

it.each<QueryLanguage>(["sql", "promql"])("%s 拼起来和原文一样", (language) => {
  const text = 'SELECT a, "b"  FROM\n\tt -- 注释\n# x\nWHERE a > 1.5 ';
  expect(tokens(language, text).map((one) => one.text).join("")).toBe(text);
});

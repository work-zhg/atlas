/** 图上的数字、颜色：相邻刻度分得开、不同取值不撞色、热力图的深浅代表大小。 */
import { describe, expect, it } from "vitest";

import { EMPTY_TEXT, colorScale, plotConfig } from "./charts";
import { formatValue, typeFormat } from "./format";
import type { ChartViewSpec, QueryResult } from "./types";

const tick = (v: number, t: "integer" | "decimal" | "percent" = "integer") => formatValue(v, typeFormat(t), true);

describe("坐标轴刻度", () => {
  it("大数换单位后相邻刻度不会写成同一个数", () => {
    expect([8e7, 1e8, 1.2e8, 1.4e8].map((v) => tick(v))).toEqual(["8,000 万", "1 亿", "1.2 亿", "1.4 亿"]);
    expect([8000, 10000, 12000, 14000].map((v) => tick(v))).toEqual(["8,000", "1 万", "1.2 万", "1.4 万"]);
  });

  it("小数刻度留一位", () => {
    expect([0, 0.5, 1, 1.5].map((v) => tick(v, "decimal"))).toEqual(["0", "0.5", "1", "1.5"]);
    expect(tick(70370000, "decimal")).toBe("7,037 万");
  });
});

describe("分类颜色", () => {
  const models = [
    "MiniMax-M3", "MiniMax-M3.1-Flash", "MiniMax-M4", "qwen4-35b-a3b", "qwen3-embedding-0.6b",
    "qwen3-embedding-4b", "qwen3-reranker-0.6b", "qwen3-reranker-4b", "qwen3-reranker-8b",
  ];

  it("10 个以内不撞色，和先后次序无关", () => {
    const a = colorScale(models);
    expect(new Set(a.range).size).toBe(models.length);
    const b = colorScale([...models].reverse());
    expect(Object.fromEntries(b.domain.map((v, i) => [v, b.range[i]]))).toEqual(
      Object.fromEntries(a.domain.map((v, i) => [v, a.range[i]])),
    );
  });

  it("超过 10 个才会重复", () => {
    expect(new Set(colorScale(Array.from({ length: 13 }, (_, i) => `v${i}`)).range).size).toBe(10);
  });
});

describe("热力图", () => {
  const result = {
    columns: [
      { key: "d0", label: "失败原因", kind: "dim", metric: null, data_type: null },
      { key: "d1", label: "模型", kind: "dim", metric: null, data_type: null },
      { key: "m0", label: "失败次数", kind: "metric", metric: "u", data_type: "integer" },
    ],
    rows: [["限流", "a", 726], [null, "b", 69]],
  } as unknown as QueryResult;

  it("颜色是连续的一条色带；没有值的那组写（空）", () => {
    const c = plotConfig({ type: "Heatmap", options: {}, metric_props: {} } as unknown as ChartViewSpec, result)!;
    expect(c.scale).toMatchObject({ color: { type: "linear" } });
    expect((c.data as Record<string, unknown>[])[1]!.d0).toBe(EMPTY_TEXT);
  });
});

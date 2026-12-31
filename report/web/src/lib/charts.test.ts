import { describe, expect, it } from "vitest";

import { darkCells, EMPTY_TEXT, byteTicks, colorScale, distinctTicks, plotConfig, timeTicks } from "./charts";
import { formatValue, typeFormat } from "./format";
import type { ChartViewSpec, DataType, QueryResult } from "./types";

const tick = (v: number, t: DataType = "integer") => formatValue(v, typeFormat(t), true);

describe("坐标轴刻度", () => {
  it("大数换单位后相邻刻度不会写成同一个数", () => {
    expect([8e7, 1e8, 1.2e8, 1.4e8].map((v) => tick(v))).toEqual(["8,000 万", "1 亿", "1.2 亿", "1.4 亿"]);
    expect([8000, 10000, 12000, 14000].map((v) => tick(v))).toEqual(["8,000", "1 万", "1.2 万", "1.4 万"]);
  });

  it("小数刻度留一位", () => {
    expect([0, 0.5, 1, 1.5].map((v) => tick(v, "decimal"))).toEqual(["0", "0.5", "1", "1.5"]);
    expect(tick(70370000, "decimal")).toBe("7,037 万");
    expect([0, 0.02, 0.04, 0.12].map((v) => tick(v, "decimal"))).toEqual(["0", "0.02", "0.04", "0.12"]);
    expect([0.004, 0.02, 0.35, 12.345].map((v) => formatValue(v, typeFormat("decimal")))).toEqual(["0.004", "0.020", "0.35", "12.35"]);
  });

  it("数很小时刻度不重复", () => {
    const labels = (max: number, t: DataType) => distinctTicks((v) => tick(v, t))(0, max, 5).map((v) => tick(v, t));
    expect(labels(1, "integer")).toEqual(["0", "1"]);
    expect(labels(3, "integer")).toEqual(["0", "1", "2", "3"]);
    expect(labels(40, "integer")).toEqual(["0", "10", "20", "30", "40"]);
    expect(labels(0.0004, "percent")).toEqual(["0%"]);
    expect(labels(0.004, "percent")).toEqual(["0%", "0.1%", "0.2%", "0.3%", "0.4%"]);
    expect(labels(1, "decimal")).toEqual(["0", "0.2", "0.4", "0.6", "0.8", "1"]);
  });

  it("容量按 1024 进位", () => {
    expect([0, 512, 1536, 201326592, 12.5 * 1024 ** 3].map((v) => tick(v, "bytes"))).toEqual([
      "0 B", "512 B", "1.5 KB", "192 MB", "12.5 GB",
    ]);
    expect(tick(1024 ** 3 - 9000, "bytes")).toBe("1 GB");
    expect(byteTicks(0, 13.4e9, 6).map((v) => tick(v, "bytes"))).toEqual(["0 B", "5 GB", "10 GB"]);
    expect(byteTicks(0, 1.6e9, 6).map((v) => tick(v, "bytes"))).toEqual(["0 B", "256 MB", "512 MB", "768 MB", "1 GB", "1.25 GB"]);
  });
});

describe("指标的单位", () => {
  it("写在数后面，百分号不空格，换了万、亿的连在一起", () => {
    const said = (v: number, t: DataType, unit: string) => formatValue(v, typeFormat(t, unit));
    expect([said(355.98, "decimal", "元"), said(3380, "integer", " 次 "), said(1.52, "decimal", "%"), said(23456, "decimal", "元")]).toEqual(["356.0 元", "3,380 次", "1.52%", "2.35 万元"]);
  });

  it("比率、容量自己带单位，不再加", () => {
    expect(formatValue(0.29, typeFormat("percent", "%"))).toBe("29.0%");
    expect(formatValue(2048, typeFormat("bytes", "B"))).toBe("2 KB");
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

  it("同一张图里不用容易看混的两个颜色", () => {
    const { range } = colorScale(["agent", "dataplatform", "dataplatform-worker", "knowledge", "log-collector"]);
    expect(range.includes("#10B981") && range.includes("#14B8A6")).toBe(false);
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

  it("只有深色的格子用白字：数值都很大时，浅的那些也是深字", () => {
    const dark = darkCells([900, 950, 1000, null]);
    expect([900, 950, 1000, null].map(dark)).toEqual([false, false, true, false]);
    expect(darkCells([5, 5])(5)).toBe(false);
  });
});

const clocks = (count: number, cell: number, start = Date.UTC(2026, 11, 25, 9, 0)) =>
  Array.from({ length: count }, (_, i) =>
    new Date(start + i * cell * 1000).toISOString().replace("T", " ").slice(0, cell % 60 ? 19 : 16),
  );

describe("带钟点的时间轴", () => {
  const labels = (values: string[]) => {
    const t = timeTicks(values)!;
    return values.filter((v) => t.shown.has(v)).map(t.text);
  };

  it("标签落在整点上，不超过 8 个", () => {
    expect(labels(clocks(120, 30))).toEqual(["09:00", "09:10", "09:20", "09:30", "09:40", "09:50"]);
    expect(labels(clocks(288, 300))).toEqual(["09:00", "12:00", "15:00", "18:00", "21:00", "12-26", "03:00", "06:00"]);
  });

  it("看得久就只写日期", () => {
    const got = labels(clocks(180, 7200, Date.UTC(2026, 11, 10)));
    expect(got.length).toBeLessThanOrEqual(8);
    expect(got.every((t) => /^12-\d\d$/.test(t))).toBe(true);
  });

  it("按日、按月的照原样写", () => {
    expect(timeTicks(["2026-12-01", "2026-12-02"])).toBeNull();
    expect(timeTicks(["2026-11", "2026-12"])).toBeNull();
  });
});

describe("参考线", () => {
  const line = (options: ChartViewSpec["options"], values: string[]) =>
    plotConfig({ type: "Line", options }, {
      columns: [
        { key: "d0", label: "时间", kind: "time", metric: null, data_type: null },
        { key: "m0", label: "使用率", kind: "metric", metric: "u", data_type: "percent" },
      ],
      rows: values.map((v, i) => [v, i === 1 ? null : 0.5]),
    } as unknown as QueryResult)!;

  it("监控的线从 0 起画，点多时不画圆点，没有数的格子留空", () => {
    const c = line({ refs: [{ value: 0.9, label: "告警线 90%" }] }, clocks(120, 30));
    expect(c.scale).toMatchObject({ y: { zero: true } });
    expect(c.point).toBeUndefined();
    expect((c.data as Record<string, unknown>[])[1]!.m0).toBeNull();
    expect(c.annotations).toMatchObject([{ type: "lineY", data: [0.9], labels: [{ text: "告警线 90%" }] }]);
  });

  it("按日的图照旧", () => {
    const c = line({}, ["2026-12-01", "2026-12-02", "2026-12-03"]);
    expect((c.scale as { y: object }).y).not.toHaveProperty("zero");
    expect(c.point).toBeDefined();
    expect(c.annotations).toBeUndefined();
  });
});

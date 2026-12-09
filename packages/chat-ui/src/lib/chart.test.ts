/**
 * 图表在时间线上的位置（ChartTimeline）与能不能画（RenderGuard）、数据表。
 */
import { describe, expect, it } from "vitest";

import { cannotDraw, chartTsv } from "./chart";
import { timelineEntries } from "./conversation";
import type { AnyTraceEvent, ChartSnapshot } from "./events";
import { applyEvent, initialRunState, type RunState } from "./run-reducer";

const CHART: ChartSnapshot = {
  id: "chart_1",
  kind: "Line",
  title: "2026 年各地区月销售额",
  config: {
    xField: "month",
    yField: "amount",
    data: [
      { month: "1月", amount: 82 },
      { month: "2月", amount: null },
    ],
  },
  columns: [
    { name: "month", type: "text" },
    { name: "amount", type: "number" },
  ],
  rows: 2,
  bytes: 200,
  catalog_version: "2.6",
  origin: { kind: "inline" },
};

let seq = 0;
function ev(type: string, data: Record<string, unknown>): AnyTraceEvent {
  seq += 1;
  return { seq, thread_seq: seq, run_id: "r1", ts: "2026-12-09T00:00:00Z", depth: 0, type, data } as AnyTraceEvent;
}

function feed(...events: AnyTraceEvent[]): RunState {
  return events.reduce((state, e) => applyEvent(state, e), initialRunState);
}

describe("图表单独成一项", () => {
  it("画成的图出现在调用的位置，前后的步骤照常分组；退回的那次留在步骤里", () => {
    const state = feed(
      ev("tool.started", { call_id: "c1", name: "execute", args: { command: "python sum.py" } }),
      ev("tool.completed", { call_id: "c1", status: "success" }),
      ev("tool.started", { call_id: "c2", name: "render_chart", args: { type: "Line" } }),
      ev("tool.failed", { call_id: "c2", error: "yField 是 sales，但数据里没有这一列" }),
      ev("tool.started", { call_id: "c3", name: "render_chart", args: { type: "Line" } }),
      ev("tool.completed", { call_id: "c3", status: "success", artifact: { chart: CHART } }),
      ev("tool.started", { call_id: "c4", name: "read_file", args: { file_path: "a.md" } }),
      ev("tool.completed", { call_id: "c4", status: "success" }),
    );
    const entries = timelineEntries(state);
    expect(entries.map((e) => e.kind)).toEqual(["steps", "chart", "steps"]);
    const [before, chart, after] = entries;
    expect(before?.kind === "steps" && before.calls.map((c) => c.callId)).toEqual(["c1", "c2"]);
    expect(chart?.kind === "chart" && chart.chart.id).toBe("chart_1");
    expect(after?.kind === "steps" && after.calls.map((c) => c.callId)).toEqual(["c4"]);
  });

  it("CLI 的工具名（mcp__atlas__render_chart）画成了一样单独成项", () => {
    const state = feed(
      ev("tool.started", { call_id: "toolu_1", name: "mcp__atlas__render_chart", args: {} }),
      ev("tool.completed", { call_id: "toolu_1", status: "success", artifact: { chart: CHART } }),
    );
    expect(timelineEntries(state).map((e) => e.kind)).toEqual(["chart"]);
  });
});

describe("RenderGuard", () => {
  it("认识的类型和版本才画", () => {
    expect(cannotDraw(CHART)).toBeNull();
    expect(cannotDraw({ ...CHART, kind: "WordCloud" })).toContain("WordCloud");
    expect(cannotDraw({ ...CHART, catalog_version: "3.0" })).toContain("不认识");
  });
});

describe("复制表格", () => {
  it("制表符分隔，空值写空", () => {
    expect(chartTsv(CHART)).toBe("month\tamount\n1月\t82\n2月\t");
  });
});

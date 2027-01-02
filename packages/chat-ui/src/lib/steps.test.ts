import { describe, expect, it } from "vitest";

import type { ToolCall } from "./run-reducer";
import { isFailed, stepsMark, stepsTitle, stepView, toolLabel, type StepVocab } from "./steps";

const vocab: StepVocab = {
  search: { icon: "search", label: "查找文件", target: ["pattern", "path"] },
  execute: { icon: "terminal", label: "运行命令", target: ["command"] },
};

const call = (over: Partial<ToolCall>): ToolCall => ({ callId: "c1", name: "x", status: "running", depth: 0, ...over });

describe("stepView", () => {
  it("平台工具按后端给的说法显示", () => {
    expect(stepView(call({ name: "search", args: { pattern: "*.md" } }), vocab)).toEqual({
      icon: "search",
      label: "查找文件",
      target: "*.md",
    });
    expect(stepView(call({ name: "mcp__atlas__execute", args: { command: "ls\npwd" } }), vocab).target).toBe("ls");
  });

  it("MCP 工具按事件里的来源显示，不看名字的形状", () => {
    const v = stepView(call({ name: "github__search", mcp: { server: "github", tool: "search" } }), vocab);
    expect(v).toMatchObject({ icon: "plug", label: "调用 github · search" });
    expect(stepView(call({ name: "Write hello.py" }), vocab)).toMatchObject({ icon: "wrench", label: "Write hello.py" });
  });

  it("标题和审批卡片用同一份说法", () => {
    expect(stepsTitle([call({ name: "execute", args: { command: "pnpm test" } })], vocab)).toBe("正在运行命令 pnpm test…");
    expect(toolLabel("execute", vocab)).toBe("运行命令");
    expect(toolLabel("github__search", vocab)).toBe("github__search");
  });

  it("等确认的步骤不算正在执行", () => {
    const held = call({ held: true });
    expect([stepsMark([held]), stepsTitle([held, held], vocab)]).toEqual(["clock", "等待确认"]);
    expect(stepsTitle([held, call({ name: "execute", args: { command: "ls" } })], vocab)).toBe("正在运行命令 ls…");
  });

  it("没有执行的不算做过，不确定的单独说，真失败了才说没成功", () => {
    const ok = call({ status: "ok", outcome: "done" });
    const notRun = call({ status: "error", outcome: "not_run" });
    const unknown = call({ status: "error", outcome: "unknown" });
    const failed = call({ status: "error", outcome: "failed" });
    expect([ok, notRun, unknown, failed].map(isFailed)).toEqual([false, false, false, true]);
    expect(stepsTitle([ok, notRun], vocab)).toBe("已完成 1 个步骤");
    expect(stepsTitle([notRun], vocab)).toBe("1 个步骤未执行");
    expect([[ok, notRun], [notRun], [ok, unknown], [failed]].map(stepsMark)).toEqual(["check", "ban", "alert", "alert"]);
    expect(stepsTitle([ok, unknown], vocab)).toBe("已完成 1 个步骤，1 个结果未知");
    expect(stepsTitle([ok, failed, unknown], vocab)).toBe("已完成 3 个步骤，1 个没成功");
  });
});

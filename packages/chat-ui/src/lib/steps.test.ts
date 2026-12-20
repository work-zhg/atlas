import { describe, expect, it } from "vitest";

import type { ToolCall } from "./run-reducer";
import { stepsTitle, stepView, toolLabel, type StepVocab } from "./steps";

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
    // CLI 里的平台工具带 bridge 的前缀
    expect(stepView(call({ name: "mcp__atlas__execute", args: { command: "ls\npwd" } }), vocab).target).toBe("ls");
  });

  it("MCP 工具按事件里的来源显示，不看名字的形状", () => {
    const v = stepView(call({ name: "github__search", mcp: { server: "github", tool: "search" } }), vocab);
    expect(v).toMatchObject({ icon: "plug", label: "调用 github · search" });
    // 没有来源的（CLI 自己的工具）原样显示
    expect(stepView(call({ name: "Write hello.py" }), vocab)).toMatchObject({ icon: "wrench", label: "Write hello.py" });
  });

  it("标题和审批卡片用同一份说法", () => {
    expect(stepsTitle([call({ name: "execute", args: { command: "pnpm test" } })], vocab)).toBe("正在运行命令 pnpm test…");
    expect(toolLabel("execute", vocab)).toBe("运行命令");
    expect(toolLabel("github__search", vocab)).toBe("github__search");
  });
});

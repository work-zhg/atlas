import { describe, expect, it } from "vitest";

import { cliModeLabel, mcpDriftText } from "./labels";

describe("CLI 权限模式的名称", () => {
  it("平台取值和 CLI 协议里的编号显示成同一个名字", () => {
    expect(cliModeLabel("accept_edits")).toBe("接受编辑");
    expect(cliModeLabel("acceptEdits")).toBe("接受编辑");
    expect(cliModeLabel("manual")).toBe(cliModeLabel("default"));
  });

  it("没有的说不支持，认不出的原样显示", () => {
    expect(cliModeLabel(null)).toBe("不支持");
    expect(cliModeLabel(undefined, "—")).toBe("—");
    expect(cliModeLabel("yolo")).toBe("yolo");
    expect(mcpDriftText("someday")).toBe("someday");
  });
});

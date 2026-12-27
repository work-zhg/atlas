import { describe, expect, it } from "vitest";

import { argFields, knownCall } from "./approval-args";

describe("确认卡片上的参数", () => {
  it("CLI 的工具名各叫各的，按参数的样子认出是命令、改文件还是写文件", () => {
    expect(knownCall({ command: "ls" })?.name).toBe("execute");
    expect(knownCall({ path: "a.py", old_string: "1", new_string: "2" })).toMatchObject({
      name: "edit_file",
      args: { file_path: "a.py" },
    });
    expect(knownCall({ file_path: "a.py", content: "x" })).toEqual({ name: "write_file", args: { file_path: "a.py", content: "x" } });
    expect(knownCall({ url: "https://a.test" })).toBeNull();
  });

  it("其余的逐项列出来，不铺原始 JSON", () => {
    expect(argFields({ url: "https://a.test", paths: ["a", "b"], empty: "", none: null, limit: 3 })).toEqual([
      { label: "网址", text: "https://a.test" },
      { label: "文件", text: "a\nb" },
      { label: "limit", text: "3" },
    ]);
  });
});

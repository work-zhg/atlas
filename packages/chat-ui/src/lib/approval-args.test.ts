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

  it("带层次的参数按层次排开，有名称的用名称做标题", () => {
    expect(
      argFields({
        steps: [{ name: "汇总意见", reviewers: ["法务主管", "法务"], instructions: "写清风险" }, { name: "归档" }],
        roles: [{ role: "法务", members: ["王芳"] }],
        form: { 合同金额: 860000, 要盖章: true, 备注: "" },
      }),
    ).toEqual([
      {
        label: "步骤",
        fields: [
          { label: "汇总意见", fields: [{ label: "评审人", text: "法务主管\n法务" }, { label: "工作说明", text: "写清风险" }] },
          { label: "归档", fields: [] },
        ],
      },
      { label: "角色", fields: [{ label: "1", fields: [{ label: "角色", text: "法务" }, { label: "成员", text: "王芳" }] }] },
      { label: "表单", fields: [{ label: "合同金额", text: "860000" }, { label: "要盖章", text: "是" }] },
    ]);
  });

  it("空列表表示清空，要让人看见", () => {
    expect(argFields({ steps: [{ name: "写代码", entry_reviewers: [] }], rows: [["a", 1], null] })).toEqual([
      { label: "步骤", fields: [{ label: "写代码", fields: [{ label: "entry_reviewers", text: "（空）" }] }] },
      { label: "rows", fields: [{ label: "1", text: "a\n1" }, { label: "2", text: "null" }] },
    ]);
  });
});

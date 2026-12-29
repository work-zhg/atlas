import { describe, expect, it } from "vitest";

import { allFolders, extensionOf, fileHref, folderTree, resolveLink, stemOf } from "./paths";
import type { WikiFile } from "./types";

const file = (path: string): WikiFile => ({ path, kind: "markdown", size: 1, blob_id: path });

describe("文件名", () => {
  it.each([
    ["产品/订单 v1.2.md", "md", "订单 v1.2"],
    ["Makefile", "", "Makefile"],
    ["技术/.env", "", ".env"],
    ["表.XLSX", "xlsx", "表"],
  ])("%s", (path, extension, stem) => {
    expect([extensionOf(path), stemOf(path)]).toEqual([extension, stem]);
  });
});

describe("文件里的链接", () => {
  it.each([
    ["产品/a.md", "退款.md", "产品/退款.md", ""],
    ["产品/a.md", "./%E9%80%80%E6%AC%BE.md#%E4%B8%83%E5%A4%A9", "产品/退款.md", "七天"],
    ["产品/深/a.md", "../../首页.md?x=1", "首页.md", ""],
    ["产品/a.md", "/技术/b.md", "技术/b.md", ""],
    ["a.md", "../../b.md", "b.md", ""],
    ["a.md", "100%.md", "100%.md", ""],
  ])("在 %s 里写 %s", (from, href, path, id) => {
    expect(resolveLink(from, href)).toEqual({ kind: "file", path, id });
  });

  it.each(["https://example.com", "mailto:a@example.com", "//example.com/x", "javascript:alert(1)"])("外部地址：%s", (href) => {
    expect(resolveLink("a.md", href)).toEqual({ kind: "outside" });
  });

  it("本文件里的位置", () => {
    expect(resolveLink("a.md", "#规则")).toEqual({ kind: "anchor", id: "规则" });
  });
});

describe("目录", () => {
  const files = ["首页.md", "产品/a.md", "产品/深/b.md", "技术/第 10 章/c.md", "技术/第 2 章/d.md"].map(file);

  it("按文件夹收起来，顺序和给的一样", () => {
    const root = folderTree(files);
    expect(root.files.map((f) => f.path)).toEqual(["首页.md"]);
    expect(root.folders.map((f) => f.name)).toEqual(["产品", "技术"]);
    expect(root.folders[0]?.folders[0]?.files[0]?.path).toBe("产品/深/b.md");
  });

  it("能选的文件夹，包括只装着文件夹的", () => {
    expect(allFolders(files)).toEqual(["产品", "产品/深", "技术", "技术/第 2 章", "技术/第 10 章"]);
  });
});

it("地址里带路径和修改编号", () => {
  expect(fileHref("p1")).toBe("/projects/p1");
  expect(fileHref("p1", "产品/a b.md", "abc")).toBe("/projects/p1?path=%E4%BA%A7%E5%93%81%2Fa+b.md&commit=abc");
});

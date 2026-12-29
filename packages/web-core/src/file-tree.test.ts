import { expect, it } from "vitest";

import { folderTree } from "./file-tree";

it("按文件夹收起来，顺序和给的一样", () => {
  const root = folderTree(["首页.md", "产品/a.md", "产品/深/b.md", "技术/第 10 章/c.md"].map((path) => ({ path })));
  expect(root.files.map((f) => f.path)).toEqual(["首页.md"]);
  expect(root.folders.map((f) => f.name)).toEqual(["产品", "技术"]);
  expect(root.folders[0]?.folders[0]).toMatchObject({ path: "产品/深", name: "深", files: [{ path: "产品/深/b.md" }] });
});

import { describe, expect, it } from "vitest";

import { refsOf, textOf } from "../lib/conversation";
import { sameRef, sourcesFor } from "./source";
import { fileRef, projectRef } from "./wiki";

const project = { id: "p1", name: "订单后台" };

describe("引用", () => {
  it("智能体启用了哪个系统的技能，才能引用哪个系统", () => {
    expect(sourcesFor(["dataviz"])).toEqual([]);
    expect(sourcesFor(["dataviz", "wiki"]).map((s) => s.system)).toEqual(["wiki"]);
  });

  it("引用里写明是哪个项目的哪个文件，点开是 Wiki 里的那一页", () => {
    expect(projectRef(project)).toEqual({ system: "wiki", item: "p1", name: "订单后台", href: "/wiki-ui/projects/p1" });
    expect(fileRef(project, "产品/A&B #1.md")).toEqual({
      system: "wiki",
      item: "p1/产品/A&B #1.md",
      name: "A&B #1.md",
      place: "订单后台 / 产品",
      href: `/wiki-ui/projects/p1?path=${encodeURIComponent("产品/A&B #1.md").replace(/%20/g, "+")}`,
    });
    expect(fileRef(project, "首页.md").place).toBe("订单后台");
  });

  it("同一个文件选中的内容不同，算两项", () => {
    const file = fileRef(project, "a.md");
    expect(sameRef(file, { ...file, name: "别的名字" })).toBe(true);
    expect(sameRef(file, { ...file, quote: "第一段" })).toBe(false);
  });

  it("消息里的引用和文字分开取", () => {
    const ref = fileRef(project, "a.md");
    const content = [{ type: "text", text: "改一下" }, { type: "reference", ...ref }];
    expect(refsOf(content)).toEqual([ref]);
    expect(textOf(content)).toBe("改一下");
  });
});

import type { ChatRef } from "@atlas/web-core";
import { afterEach, describe, expect, it, vi } from "vitest";

import { refsOf, textOf } from "../lib/conversation";
import { touchedFiles } from "./changed";
import { heldAs, projectOf, withRef } from "./refs";
import { type Change, type ChangedFile, localPage, sourcesFor } from "./source";
import { wikiSource } from "./wiki";

const project = { id: "p1", name: "订单后台" };
const ref = (path?: string, quote?: string): ChatRef => ({ ...wikiSource.refOf(project, path), ...(quote && { quote }) });

describe("引用", () => {
  it("智能体启用了哪个系统的技能，才能引用哪个系统", () => {
    expect(sourcesFor(["dataviz"])).toEqual([]);
    expect(sourcesFor(["dataviz", "wiki"]).map((s) => s.system)).toEqual(["wiki"]);
  });

  it("写明是哪个项目的哪个文件夹、哪个文件，点开是 Wiki 里的那一页", () => {
    expect(ref()).toEqual({ system: "wiki", item: "p1", name: "订单后台", href: "/wiki-ui/projects/p1" });
    expect(ref("产品/规则/")).toEqual({
      system: "wiki",
      item: "p1/产品/规则/",
      name: "规则",
      place: "订单后台 / 产品",
      href: "/wiki-ui/projects/p1?path=%E4%BA%A7%E5%93%81%2F%E8%A7%84%E5%88%99%2F",
    });
    expect(ref("产品/A&B #1.md")).toMatchObject({ item: "p1/产品/A&B #1.md", name: "A&B #1.md", place: "订单后台 / 产品" });
    expect(ref("首页.md").place).toBe("订单后台");
    expect(projectOf(ref("产品/a.md"))).toBe("p1");
  });

  it("引用了上一级，里面的都算包含", () => {
    expect(heldAs([ref("产品/")], ref("产品/a.md"))).toBe("above");
    expect(heldAs([ref("产品/")], ref("产品/"))).toBe("itself");
    expect(heldAs([ref("产品/")], ref("产品说明.md"))).toBeNull();
    expect(heldAs([ref()], ref("产品/深/"))).toBe("above");
    expect(heldAs([ref("产品/a.md")], ref("产品/"))).toBeNull();
    expect(heldAs([ref("产品/a.md", "第一段")], ref("产品/a.md"))).toBeNull();
    expect(heldAs([ref()], { ...ref(), system: "docs" })).toBeNull();
  });

  it("再引用上一级，之前单独引用的合并进去，选中的内容留着", () => {
    const chosen = ref("产品/a.md", "第一段");
    const before = [ref("产品/a.md"), chosen, ref("技术/b.md")];
    expect(withRef(before, ref("产品/"))).toEqual([chosen, ref("技术/b.md"), ref("产品/")]);
    expect(withRef([ref()], ref("产品/a.md"))).toEqual([ref()]);
    expect(withRef(before, chosen)).toBe(before);
    expect(withRef(before, ref("产品/a.md", "第二段"))).toHaveLength(4);
  });

  it("消息里的引用和文字分开取", () => {
    const content = [{ type: "text", text: "改一下" }, { type: "reference", ...ref("a.md") }];
    expect(refsOf(content)).toEqual([ref("a.md")]);
    expect(textOf(content)).toBe("改一下");
  });
});

describe("回复里的链接", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    ["/wiki-ui/projects/p1?path=a.md&q=七天", "/wiki-ui/projects/p1?path=a.md&q=%E4%B8%83%E5%A4%A9"],
    ["https://example.com/wiki-ui/projects/p1", "/wiki-ui/projects/p1"],
    ["https://example.org/wiki-ui/projects/p1", null],
    ["/wiki-ui-old/projects/p1", null],
    ["/atlas-ui/chat/t1", null],
  ])("%s", (href, page) => {
    vi.stubGlobal("window", { location: new URL("https://example.com/atlas-ui/chat/t1") });
    expect(localPage(href)).toBe(page);
  });
});

describe("这段对话改过的文件", () => {
  const file = (path: string, over: Partial<ChangedFile> = {}) => ({ path, old_path: null, change: "modified", ...over }) as ChangedFile;
  const change = (commit: string, files: ChangedFile[], over: Partial<Change> = {}) => ({ project_id: "p1", commit, files, undone_by: null, reverts: null, ...over }) as Change;
  const seen = (...changes: Change[]) => touchedFiles({ projects: [], hidden: [], changes }).map((t) => [t.file.path, t.commit]);

  it("同一个文件改了几次，点开看最后一次", () => {
    expect(seen(change("c1", [file("a.md"), file("b.md")]), change("c2", [file("a.md")]))).toEqual([
      ["a.md", "c2"],
      ["b.md", "c1"],
    ]);
    expect(touchedFiles(undefined)).toEqual([]);
  });

  it("改了名的只算新名字", () => {
    expect(seen(change("c1", [file("a.md")]), change("c2", [file("b.md", { old_path: "a.md", change: "renamed" })]))).toEqual([["b.md", "c2"]]);
  });

  it("撤销了的不算，撤销本身也不算", () => {
    expect(seen(change("c1", [file("a.md")], { undone_by: "c2" }), change("c2", [file("a.md")], { reverts: "c1" }))).toEqual([]);
    expect(seen(change("c2", [file("a.md")], { reverts: "别的对话改的" }))).toEqual([["a.md", "c2"]]);
  });
});

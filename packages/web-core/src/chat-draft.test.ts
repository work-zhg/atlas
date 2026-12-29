import { describe, expect, it } from "vitest";

import { chatDraftUrl, MAX_QUOTE, MAX_REFS, readChatDraft, type ChatRef } from "./chat-draft";

const ref: ChatRef = { system: "wiki", item: "p1/产品/订单 & 导出#1.md", name: "订单导出.md", place: "订单后台 / 产品" };

const passed = (url: string) => readChatDraft(new URL(url, "https://example.com").hash);

describe("带着引用打开新对话", () => {
  it("对方读到的和给出去的一样", () => {
    const draft = { refs: [{ ...ref, quote: "单次 100% 导出 + 5 万行\n第二行" }], text: "新建文件：" };
    expect(chatDraftUrl(draft)).toMatch(/^\/atlas-ui\/#draft=/);
    expect(passed(chatDraftUrl(draft))).toEqual(draft);
  });

  it("太长的所选内容、太多的引用只带前面的", () => {
    const got = passed(chatDraftUrl({ refs: Array.from({ length: 12 }, () => ({ ...ref, quote: "字".repeat(MAX_QUOTE + 5) })) }));
    expect(got?.refs).toHaveLength(MAX_REFS);
    expect(got?.refs[0]?.quote).toHaveLength(MAX_QUOTE);
  });

  it.each(["", "#x=1", "#draft=%7B", "#draft=%7B%22refs%22%3A1%7D"])("看不懂的当作没有：%s", (hash) => {
    expect(readChatDraft(hash)).toBeNull();
  });

  it("缺了关键字段的引用不要", () => {
    const hash = `#draft=${encodeURIComponent(JSON.stringify({ refs: [{ system: "wiki" }, ref] }))}`;
    expect(readChatDraft(hash)?.refs).toEqual([ref]);
  });

  it.each([
    ["/wiki-ui/projects/p1?path=a.md", "/wiki-ui/projects/p1?path=a.md"],
    ["https://example.org/a", undefined],
    ["//example.org/a", undefined],
    ["/\\example.org/a", undefined],
    ["javascript:alert(1)", undefined],
  ])("引用只能链到本站的页面：%s", (href, kept) => {
    const hash = `#draft=${encodeURIComponent(JSON.stringify({ refs: [{ ...ref, href }] }))}`;
    expect(readChatDraft(hash)?.refs[0]?.href).toBe(kept);
  });
});

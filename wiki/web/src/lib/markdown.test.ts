import { describe, expect, it } from "vitest";

import { splitArticle } from "./markdown";

describe("标题和正文分开", () => {
  it.each([
    ["# 订单导出\n\n单次最多 5 万行", "订单导出", "\n单次最多 5 万行"],
    ["\n# **退款** [规则](a.md) `v2` #\n正文", "退款 规则 v2", "正文"],
    ["---\ntags: [a]\n---\n# 标题\n正文", "标题", "正文"],
    ["\uFEFF# 标题", "标题", ""],
  ])("%j", (text, title, body) => {
    expect(splitArticle(text)).toEqual({ title, body });
  });

  it.each(["正文\n# 后面的标题", "## 二级标题\n正文", "#不是标题", ""])("没有一级标题的原样：%j", (text) => {
    expect(splitArticle(text)).toEqual({ title: null, body: text });
  });
});

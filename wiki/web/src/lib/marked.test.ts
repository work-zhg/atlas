import { describe, expect, it } from "vitest";

import { linesOf, partsOf, stepsOf, wholeFile } from "./lines";
import { markedArticle } from "./marked";
import type { Line } from "./types";

const line = (op: Line["op"], text: string, ...marks: [number, number][]): Line => ({ op, text, marks });
const pair = (old: string, now: string): Line[] => {
  let start = 0;
  while (start < Math.min(old.length, now.length) && old[start] === now[start]) start++;
  let end = 0;
  while (end < Math.min(old.length, now.length) - start && old.at(-1 - end) === now.at(-1 - end)) end++;
  const marks = (text: string): [number, number][] => (text.length - end > start ? [[start, text.length - end]] : []);
  return [line("-", old, ...marks(old)), line("+", now, ...marks(now))];
};
const same = (text: string) => text.split("\n").map((t) => line(" ", t));
const source = (...lines: Line[]) => markedArticle(lines).pieces.map((p) => (p.kind === "text" ? p.source : p.lines.map((l) => l.op + l.text)));

describe("补全整个文件", () => {
  const hunk = (new_start: number, ...lines: Line[]) => ({ label: null, old_start: new_start, new_start, lines });

  it("改动以外的行从新内容里补上", () => {
    const whole = wholeFile("一\r\n二\n三\n新\n五\n", [hunk(3, line(" ", "三"), line("-", "旧"), line("+", "新"))]);
    expect(whole?.map((l) => l.op + l.text)).toEqual([" 一", " 二", " 三", "-旧", "+新", " 五"]);
  });

  it("末尾删掉的行", () => {
    expect(wholeFile("一\n", [hunk(1, line(" ", "一"), line("-", "二"))])?.map((l) => l.op)).toEqual([" ", "-"]);
  });

  it("和改动对不上的不硬拼", () => {
    expect(wholeFile("一\n二", [hunk(1, line("+", "别的"))])).toBeNull();
    expect(wholeFile("一", [hunk(5, line("+", "一"))])).toBeNull();
  });

  it("空文件没有行", () => {
    expect([linesOf(""), linesOf("\n"), linesOf("a\n\n")]).toEqual([[], [""], ["a", ""]]);
  });

  it("标出改动的位置按字算，表情也只算一个", () => {
    expect(partsOf(line("+", "🚀单次 10 万", [4, 6]))).toEqual([
      { op: " ", text: "🚀单次 " },
      { op: "+", text: "10" },
      { op: " ", text: " 万" },
    ]);
  });

  it("相近的两行放在一起，不相近的各是各的", () => {
    const steps = stepsOf([line("-", "a1", [1, 2]), line("-", "b"), line("+", "a2", [1, 2])]);
    expect(steps.map((s) => [s.old?.text, s.now?.text])).toEqual([
      ["a1", "a2"],
      ["b", undefined],
    ]);
  });
});

describe("在正文里标出改动", () => {
  it("一句话里改了几个字", () => {
    expect(source(...pair("单次最多导出 5 万行。", "单次最多导出 10 万行。"))).toEqual(["单次最多导出 <del>5</del><ins>10</ins> 万行。"]);
    expect(source(...pair("- 上限 5 万", "- 上限 5 万行"))).toEqual(["- 上限 5 万<ins>行</ins>"]);
  });

  it("加粗、代码、链接里的改动，整个标出来，不把标记拆坏", () => {
    expect(source(...pair("上限**5 万行**，见", "上限**10 万行**，见"))).toEqual(["上限<del>**5 万行**</del><ins>**10 万行**</ins>，见"]);
    expect(source(...pair("用 `max_1` 限制", "用 `max_2` 限制"))).toEqual(["用 <del>`max_1`</del><ins>`max_2`</ins> 限制"]);
    expect(source(...pair("见 [规则](a.md)。", "见 [规则](b.md)。"))).toEqual(["见 <del>[规则](a.md)</del><ins>[规则](b.md)</ins>。"]);
    expect(source(...pair("**重要**：看", "重要：看"))).toEqual(["<del>**重要**</del><ins>重要</ins>：看"]);
    expect(source(...pair("**甲 [乙](a.md)** 丙", "**甲 [乙](b.md)** 丙"))).toEqual(["<del>**甲 [乙](a.md)**</del><ins>**甲 [乙](b.md)**</ins> 丙"]);
  });

  it("标记前面的列表符号、标题符号留在外面", () => {
    expect(source(line("+", "- [ ] 新的一项"), line("+", "  > ## 标题  "))).toEqual(["- [ ] <ins>新的一项</ins>\n  > ## <ins>标题</ins>  "]);
    expect(source(line("-", "1. 删掉的"))).toEqual(["1. <del>删掉的</del>"]);
  });

  it("只是序号跟着变了，不算改动", () => {
    expect(source(line("-", "2. 审批", [0, 1]), line("+", "3. 审批", [0, 1]))).toEqual(["3. 审批"]);
  });

  it("标题级别变了，两行都列出来", () => {
    expect(source(...pair("## 规则", "### 规则"))).toEqual(["## <del>规则</del>\n### <ins>规则</ins>"]);
  });

  it("分隔线、空行不套标记", () => {
    expect(source(line("+", "---"), line("-", "***"), line("+", ""), line("+", "正文"))).toEqual(["---\n\n<ins>正文</ins>"]);
  });

  it("没有改动的内容一个字不动", () => {
    const text = "段落 **粗**\n\n```js\nconst a = 1;\n\n```\n\n| a |\n|---|\n| 1 |";
    expect(source(...same(text), ...same("\n结尾"), line("+", "新"))).toEqual([`${text}\n\n结尾\n<ins>新</ins>`]);
  });
});

describe("表格", () => {
  const head = same("| 月份 | 数量 |\n|---|---|");

  it("只标改了的格子", () => {
    expect(source(...head, ...pair("| 1 月 | 5 |", "| 1 月 | 8 |"))).toEqual(["| 月份 | 数量 |\n|---|---|\n| 1 月 | <del>5</del><ins>8</ins> |"]);
  });

  it("新增、删除的行逐格标", () => {
    expect(source(...head, line("-", "| 1 月 | 5 |"), line("+", "| 2 月 | |"))).toEqual(["| 月份 | 数量 |\n|---|---|\n| <del>1 月</del> | <del>5</del> |\n| <ins>2 月</ins> |  |"]);
  });

  it("表头改了几个字", () => {
    expect(source(...pair("| 月份 | 数 |", "| 月份 | 数量 |"), ...same("|---|---|\n| 1 | 2 |"))).toEqual(["| 月份 | 数<ins>量</ins> |\n|---|---|\n| 1 | 2 |"]);
  });

  it("加了一列，表格的样子变了，按行列出来", () => {
    const lines = [line("-", "| a |"), line("-", "|---|"), line("+", "| a | b |"), line("+", "|---|---|"), line("-", "| 1 |"), line("+", "| 1 | 2 |")];
    expect(source(...lines)[0]).toContain("+| a | b |");
  });

  it("整张表是新加的", () => {
    expect(source(line("+", "| a |"), line("+", "|---|"), line("+", "| 1 |"))).toEqual(["| <ins>a</ins> |\n|---|\n| <ins>1</ins> |"]);
  });
});

describe("标不进正文的，按行列出来", () => {
  it("代码块、公式、HTML", () => {
    expect(source(...same("前\n\n```js"), ...pair("a = 1", "a = 2"), ...same("```\n\n后"))).toEqual(["前\n", ["-a = 1", "+a = 2"], "\n后"]);
    expect(source(...same("$$"), ...pair("x = 1", "x = 2"), ...same("$$"))).toEqual([[" $$", "-x = 1", "+x = 2", " $$"]]);
    expect(source(...same("<details>"), ...pair("a1", "a2"), ...same("</details>\n\n后"))).toEqual([[" <details>", "-a1", "+a2", " </details>", " "], "后"]);
  });

  it("缩进的代码；列表里缩进的是正文", () => {
    expect(source(...same("说明\n"), ...pair("    a = 1", "    a = 2"))[1]).toEqual(["-    a = 1", "+    a = 2"]);
    expect(source(...same("- 一\n"), ...pair("    上限 5", "    上限 8"))).toEqual(["- 一\n\n    上限 <del>5</del><ins>8</ins>"]);
  });

  it("文件开头的属性", () => {
    expect(source(...same("---"), ...pair("tags: a", "tags: b"), ...same("---\n正文"))).toEqual([[" ---", "-tags: a", "+tags: b", " ---"], "正文"]);
    expect(source(...same("---\ntags: a\n---\n正文"), line("+", "新"))).toEqual(["正文\n<ins>新</ins>"]);
  });
});

describe("标题", () => {
  const titles = (...lines: Line[]) => {
    const { was, title, pieces } = markedArticle(lines);
    return [was, title, pieces.map((p) => (p.kind === "text" ? p.source : p.kind))];
  };

  it("单独显示，不留在正文里", () => {
    expect(titles(...pair("# 订单导出", "# 订单导出规则"), ...same("\n正文"))).toEqual(["订单导出", "订单导出规则", ["\n正文"]]);
    expect(titles(...same("# 标题\n正文"), line("+", "新"))).toEqual(["标题", "标题", ["正文\n<ins>新</ins>"]]);
  });

  it("加上标题、去掉标题", () => {
    expect(titles(line("+", "# 新标题"), ...same("正文"))).toEqual([null, "新标题", ["正文"]]);
    expect(titles(line("-", "# 旧标题"), ...same("正文"))).toEqual(["旧标题", null, ["正文"]]);
    expect(titles(line("+", "# 新"), ...same("# 旧\n正文"))).toEqual(["旧", "新", ["# 旧\n正文"]]);
  });
});

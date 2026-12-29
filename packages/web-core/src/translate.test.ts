import { beforeEach, expect, it, vi } from "vitest";

import type { Language } from "./language";

const chinese = {
  "file.total": "共 {count} 个文件",
  "file.open": "打开 {name}",
  "model.empty": "请先<a>添加{kind}</a>，再回来",
  "model.only": "只有中文",
};
const english = {
  "file.total_one": "{count} file",
  "file.total_other": "{count} files",
  "file.open": "Open {name}",
  "model.empty": "<a>Add a {kind}</a> first",
};

async function load(language?: Language) {
  vi.resetModules();
  globalThis.__ATLAS_LANGUAGE__ = language;
  const { translator } = await import("./translate");
  return translator("app", chinese);
}

beforeEach(() => {
  globalThis.__ATLAS_LANGUAGE__ = undefined;
});

it("没有选语言时是中文", async () => {
  const t = await load();
  expect(t("file.total", { count: 1 })).toBe("共 1 个文件");
  expect(t("file.open", { name: "<b>&{count}" })).toBe("打开 <b>&{count}");
  expect(t("common.offline")).toBe("连不上服务器，请检查网络后重试");
});

it("英文按数量选单复数，没有译文的显示中文", async () => {
  const t = await load({ locale: "en-US", words: { app: english, "@atlas/web-core": { "common.offline": "Offline" } } });
  expect([0, 1, 2].map((count) => t("file.total", { count }))).toEqual(["0 files", "1 file", "2 files"]);
  expect(t("model.only")).toBe("只有中文");
  expect(t("common.offline")).toBe("Offline");
});

it("句子中间的链接交给调用的人画，别的内容都当文字", async () => {
  const t = await load({ locale: "en-US", words: { app: english } });
  const a = (said: unknown[]) => ({ link: said });
  expect(t.rich("model.empty", { a, kind: "<a>model</a>" })).toEqual([{ link: ["Add a ", "<a>model</a>"] }, " first"]);
  expect(t.rich("file.total", { count: 1 })).toEqual(["1", " file"]);
});

it("没有值的变量留空", async () => {
  const t = await load();
  expect(t("file.open", { name: undefined })).toBe("打开 ");
});

it("英文的几句话用分号连起来时去掉中间的句号", async () => {
  await load({ locale: "en-US", words: { app: english, "@atlas/web-core": { "common.clauseSeparator": "; " } } });
  const { clauses } = await import("./translate");
  expect(clauses(["Route A failed.", "Route B failed."])).toBe("Route A failed; Route B failed.");
  expect(clauses([])).toBe("");
});

import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import { expect, it } from "vitest";

import { collectWords } from "./words.mjs";

it("应用自己的和共享包的英文词条合成一份，没有词条的包跳过", () => {
  const app = mkdtempSync(path.join(tmpdir(), "words-"));
  mkdirSync(path.join(app, "src/locales"), { recursive: true });
  writeFileSync(path.join(app, "src/locales/en-US.json"), JSON.stringify({ "file.open": "Open" }));
  const words = collectWords(app, ["@atlas/site", "@atlas/web-core"]);
  expect(Object.keys(words)).toEqual(["app", "@atlas/web-core"]);
  expect(words.app).toEqual({ "file.open": "Open" });
});

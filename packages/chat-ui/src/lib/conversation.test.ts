import { afterEach, describe, expect, it, vi } from "vitest";

import { endedWithoutAnswer } from "./conversation";
import { readDraft, saveDraft } from "./draft";
import type { RunState } from "./run-reducer";

const run = (over: Partial<RunState>) => ({ status: "succeeded", text: "", blocks: [], toolCalls: [], ...over }) as unknown as RunState;

describe("endedWithoutAnswer", () => {
  it("正常结束却没有正文才算", () => {
    expect(endedWithoutAnswer(run({}))).toBe(true);
    expect(endedWithoutAnswer(run({ text: "  \n" }))).toBe(true);
    expect(endedWithoutAnswer(run({ text: "好了" }))).toBe(false);
    expect(endedWithoutAnswer(run({ blocks: ["中间说的话"] }))).toBe(false);
    expect(endedWithoutAnswer(run({ status: "failed" }))).toBe(false);
    expect(endedWithoutAnswer(run({ status: "running" }))).toBe(false);
  });
});

describe("输入框的草稿", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("按对话分开存，发出去就清掉", () => {
    const held = new Map<string, string>();
    const sessionStorage = {
      getItem: (k: string) => held.get(k) ?? null,
      setItem: (k: string, v: string) => void held.set(k, v),
      removeItem: (k: string) => void held.delete(k),
    };
    vi.stubGlobal("window", { sessionStorage });
    saveDraft("t1", "写到一半");
    expect([readDraft("t1"), readDraft("t2"), readDraft(undefined)]).toEqual(["写到一半", "", ""]);
    saveDraft("t1", "");
    expect(held.size).toBe(0);
  });
});

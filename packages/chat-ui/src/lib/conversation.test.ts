import { afterEach, describe, expect, it, vi } from "vitest";

import type { Message } from "../api/types";
import { endedWithoutAnswer, isBehind, planConversation } from "./conversation";
import { readDraft, saveDraft } from "./draft";
import { initialRunState, type PendingApproval, type RunState } from "./run-reducer";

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

describe("中途插的话", () => {
  const said = (id: string, role: Message["role"], text: string, runId = "r1"): Message => ({
    id,
    thread_id: "t1",
    run_id: runId,
    role,
    content: [{ type: "text", text }],
    created_at: "2026-12-30T00:00:00Z",
  });
  const talk = [
    said("m1", "user", "把周报发给张三"),
    said("m2", "assistant", "我先找文件。"),
    said("m3", "user", "不对，发给李四"),
    said("m4", "assistant", "已经发给李四。"),
  ];

  it("不另起一轮：跟在那次运行的回答里，顺序不变", () => {
    const { entries } = planConversation([...talk, said("m5", "user", "谢谢", "r2")], undefined, undefined);
    expect(entries.map((e) => [e.kind, e.message.id])).toEqual([
      ["user", "m1"],
      ["assistant", "m2"],
      ["user", "m5"],
    ]);
    const turn = entries[1];
    expect(turn?.kind === "assistant" && turn.said.map((one) => (one.kind === "text" ? one.text : one.message.id))).toEqual([
      "我先找文件。",
      "m3",
      "已经发给李四。",
    ]);
  });

  it("正在跑的那次由实时的时间线显示，不显示两遍", () => {
    const live: RunState = {
      ...initialRunState,
      status: "running",
      blocks: ["我先找文件。"],
      inputs: { m3: { id: "m3", content: [] } },
    };
    const { entries } = planConversation(talk.slice(0, 3), live, "r1");
    expect(entries.map((e) => e.message.id)).toEqual(["m1"]);
  });

  it("那次运行一句回答都没留下时，插的话照样看得到", () => {
    const { entries } = planConversation([talk[0]!, talk[2]!], undefined, undefined);
    expect(entries.map((e) => e.message.id)).toEqual(["m1", "m3"]);
  });
});

describe("已允许，等前一张", () => {
  const card = (id: string, callId: string) => ({ approvalId: id, toolCallId: callId, runId: "r1" }) as unknown as PendingApproval;
  const first = card("a1", "c1");
  const second = card("a2", "c2");
  const calls = (status: "running" | "ok") => [{ callId: "c2", name: "bash", status, depth: 0 }] as RunState["toolCalls"];

  it("排在前面的还没决定，这一张也还没做完，才算在等", () => {
    const live: RunState = { ...initialRunState, approvals: [first, second], pendingApprovals: [first], toolCalls: calls("running") };
    expect(isBehind(second, live, live)).toBe(true);
    expect(isBehind(first, live, live)).toBe(false);
    expect(isBehind(second, { ...live, toolCalls: calls("ok") }, live)).toBe(false);
    expect(isBehind(second, live, { ...live, pendingApprovals: [] })).toBe(false);
  });
});

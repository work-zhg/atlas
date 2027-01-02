import { afterEach, describe, expect, it, vi } from "vitest";

import type { Message } from "../api/types";
import { endedWithoutAnswer, orderOf, planConversation, timelineEntries, waitsFor } from "./conversation";
import { readDraft, saveDraft } from "./draft";
import type { CallOutcome } from "./events";
import { initialRunState, type PendingApproval, type RunState, type TimelineItem, type ToolCall } from "./run-reducer";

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

  it("停下等审批时存下的那条没有文字，不单独显示成一段空回答", () => {
    const calling = { ...said("m2", "assistant", ""), content: [{ type: "tool_use" }] } as unknown as Message;
    const live: RunState = { ...initialRunState, status: "suspended" };
    expect(planConversation([talk[0]!, calling], live, "r1").entries.map((e) => e.message.id)).toEqual(["m1"]);
  });

  it("那次运行一句回答都没留下时，插的话照样看得到", () => {
    const { entries } = planConversation([talk[0]!, talk[2]!], undefined, undefined);
    expect(entries.map((e) => e.message.id)).toEqual(["m1", "m3"]);
  });
});

describe("几项要确认的操作按顺序执行", () => {
  const card = (n: number, ordered = true) => ({ approvalId: `a${n}`, kind: "tool", toolCallId: `c${n}`, runId: "r1", ordered }) as PendingApproval;
  const [first, second, third] = [card(1), card(2), card(3)];
  const asked = (...cards: PendingApproval[]): TimelineItem[] => cards.map(({ approvalId }) => ({ kind: "approval", approvalId }));
  const call = (n: number, status: "running" | "ok" | "error", outcome?: CallOutcome) => ({ callId: `c${n}`, name: "bash", status, outcome, depth: 0 }) as ToolCall;
  const all: RunState = {
    ...initialRunState,
    approvals: [first, second, third],
    pendingApprovals: [first, second, third],
    timeline: asked(first, second, third),
    toolCalls: [call(1, "running"), call(2, "running"), call(3, "running")],
  };
  const order = (one: PendingApproval, live: RunState) => orderOf(one, live, live);

  it("前面还有没决定的，才算在等；拒绝之前说清后面几项不会执行", () => {
    const live = { ...all, pendingApprovals: [first, third] };
    expect(order(first, live)).toMatchObject({ behind: false, following: 2 });
    expect(order(second, live)).toMatchObject({ behind: true, following: 1 });
    expect(order(second, { ...live, pendingApprovals: [third] }).behind).toBe(false);
    expect(order(first, { ...live, toolCalls: [call(1, "running"), call(2, "ok", "done"), call(3, "running")] }).following).toBe(1);
  });

  it("没轮到执行的步骤算在等确认，不算正在执行", () => {
    const shown = (live: RunState) =>
      timelineEntries({ ...live, timeline: [...[1, 2, 3].map((n) => ({ kind: "tool", callId: `c${n}` }) as TimelineItem), ...live.timeline] })
        .flatMap((e) => (e.kind === "steps" ? e.calls : []))
        .map((c) => c.held ?? false);
    expect(shown(all)).toEqual([true, true, true]);
    expect(shown({ ...all, pendingApprovals: [third] })).toEqual([false, false, true]);
    expect(shown({ ...all, pendingApprovals: [first] })).toEqual([true, true, true]);
    expect(shown({ ...all, pendingApprovals: [] })).toEqual([false, false, false]);
  });

  it("前一项没有完成，后面的写明未执行和原因", () => {
    const live = { ...all, pendingApprovals: [], toolCalls: [call(1, "error", "not_run"), call(2, "error", "not_run"), call(3, "error", "not_run")] };
    expect(order(first, live)).toMatchObject({ notRun: true, afterFailure: false });
    expect(order(second, live)).toMatchObject({ notRun: true, afterFailure: true, behind: false, following: 0 });
    expect(order(second, { ...live, status: "cancelled" }).afterFailure).toBe(false);
  });

  it("只和同一批的比：上一批拒绝过，不算这一批的原因", () => {
    const live = { ...all, pendingApprovals: [], timeline: [...asked(first), { kind: "tool", callId: "c2" } as TimelineItem, ...asked(second)], toolCalls: [call(1, "error", "not_run"), call(2, "error", "not_run")] };
    expect(order(second, live)).toMatchObject({ notRun: true, afterFailure: false });
  });

  it("不按顺序执行的（命令行智能体）不说这些", () => {
    const loose = [card(1, false), card(2, false)];
    const live = { ...all, approvals: loose, pendingApprovals: loose, timeline: asked(...loose) };
    expect(loose.map((one) => order(one, live))).toMatchObject([{ behind: false, following: 0 }, { behind: false, following: 0 }]);
  });

  it("在等提问还是在等确认，说法不一样", () => {
    expect(waitsFor([])).toBeUndefined();
    expect(waitsFor([first])).toBe("decision");
    expect(waitsFor([{ ...first, kind: "question" }])).toBe("answer");
  });
});

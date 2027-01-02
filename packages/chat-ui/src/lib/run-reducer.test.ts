import { describe, expect, it } from "vitest";

import type { AnyTraceEvent } from "./events";
import { applyEvent, initialRunState, resumeCursor, type RunState } from "./run-reducer";

function ev(threadSeq: number): AnyTraceEvent {
  return {
    seq: threadSeq,
    thread_seq: threadSeq,
    run_id: "r1",
    ts: "2026-11-23T00:00:00Z",
    depth: 0,
    type: "test.noop",
    data: {},
  };
}

function feed(...seqs: number[]): RunState {
  return seqs.reduce((state, s) => applyEvent(state, ev(s)), initialRunState);
}

describe("applyEvent 的序号", () => {
  it("收过的再来一次直接丢掉（重连边界的重发）", () => {
    const state = feed(1, 2, 3);
    expect(applyEvent(state, ev(2))).toBe(state);
  });

  it("跳过的序号记下，晚到时照收，收过就不再要", () => {
    let state = feed(4, 5, 8);
    expect(state.lastSeq).toBe(8);
    expect(state.missingSeqs).toEqual([6, 7]);

    state = applyEvent(state, ev(6));
    expect(state.missingSeqs).toEqual([7]);
    expect(state.lastSeq).toBe(8);
    expect(applyEvent(state, ev(6))).toBe(state);
  });

  it("首连从回放窗口中间开始，前面的不算缺", () => {
    expect(feed(40, 41).missingSeqs).toEqual([]);
  });
});

describe("resumeCursor", () => {
  it("没有缺口：从收到过的最大序号之后接着要", () => {
    expect(resumeCursor(feed(1, 2, 3))).toBe(3);
  });

  it("有缺口：从最早的缺口之前接着要，晚发布的那条断线期间发出也能补回来", () => {
    expect(resumeCursor(feed(4, 5, 8))).toBe(5);
  });

  it("离最新太远的缺口不再往回要：补不上的缺口不能让每次重连都回放一大段", () => {
    const state: Pick<RunState, "lastSeq" | "missingSeqs"> = { lastSeq: 1000, missingSeqs: [3, 950] };
    expect(resumeCursor(state)).toBe(949);
    expect(resumeCursor({ lastSeq: 1000, missingSeqs: [3] })).toBe(1000);
  });
});

describe("思考（thinking.delta / thinking.completed）", () => {
  let n = 0;
  function at(sec: number, type: string, data: Record<string, unknown> = {}, runId = "r1"): AnyTraceEvent {
    n += 1;
    return {
      seq: n,
      thread_seq: n,
      run_id: runId,
      ts: new Date(Date.UTC(2026, 11, 14, 0, 0, sec)).toISOString(),
      depth: 0,
      type,
      data,
    } as AnyTraceEvent;
  }
  const run = (...events: AnyTraceEvent[]) => events.reduce(applyEvent, initialRunState);
  const T0 = Date.UTC(2026, 11, 14, 0, 0, 0);

  it("等模型 → 思考流出来 → 封口带用时 → 开口；按出现顺序排进时间线", () => {
    let s = run(at(0, "run.started", { thinking: "adaptive" }));
    expect(s.waitingSinceMs).toBe(T0);
    s = applyEvent(s, at(1, "thinking.delta", { text: "先想", block: 0 }));
    s = applyEvent(s, at(2, "thinking.delta", { text: "一想", block: 0 }));
    expect(s.waitingSinceMs).toBeUndefined();
    expect(s.thinking).toEqual([{ text: "先想一想", startedAtMs: T0 + 1000, active: true }]);
    s = applyEvent(s, at(4, "thinking.completed", { block: 0, duration_ms: 3000, redacted: false }));
    expect(s.thinking[0]).toMatchObject({ active: false, durationMs: 3000, redacted: false });
    s = applyEvent(s, at(5, "message.delta", { text: "答案", block: 0 }));
    expect(s.timeline).toEqual([
      { kind: "thinking", block: 0 },
      { kind: "text", block: 0 },
    ]);
  });

  it("没有思考正文（加密 / 省略）的只有 completed：补一块空的、标 redacted", () => {
    const s = run(at(0, "run.started"), at(5, "thinking.completed", { block: 0, duration_ms: 5000, redacted: true }));
    expect(s.thinking).toEqual([{ text: "", startedAtMs: T0, active: false, durationMs: 5000, redacted: true }]);
    expect(s.timeline).toEqual([{ kind: "thinking", block: 0 }]);
  });

  it("旧后端不发 completed：开口、调工具、结束时按事件时间停表", () => {
    let s = run(at(0, "run.started"), at(1, "thinking.delta", { text: "嗯" }));
    s = applyEvent(s, at(4, "tool.started", { call_id: "c1", name: "bash", args: {} }));
    expect(s.thinking[0]).toMatchObject({ active: false, durationMs: 3000 });
    s = run(at(0, "run.started"), at(1, "thinking.delta", { text: "嗯" }), at(9, "run.failed", { message: "x" }));
    expect(s.thinking[0]).toMatchObject({ active: false, durationMs: 8000 });
  });

  it("工具都做完了又在等模型：多步之间也显示等待；审批在等时不算", () => {
    let s = run(at(0, "run.started"), at(1, "tool.started", { call_id: "c1", name: "bash", args: {} }));
    expect(s.waitingSinceMs).toBeUndefined();
    s = applyEvent(s, at(3, "tool.completed", { call_id: "c1", name: "bash" }));
    expect(s.waitingSinceMs).toBe(T0 + 3000);
    s = applyEvent(s, at(4, "thinking.delta", { text: "再想", block: 1 }));
    expect(s.waitingSinceMs).toBeUndefined();
    expect(s.timeline.at(-1)).toEqual({ kind: "thinking", block: 1 });

    s = run(
      at(0, "run.started"),
      at(1, "tool.started", { call_id: "c1", name: "bash", args: {} }),
      at(2, "approval.required", { approval_id: "a1", tool_name: "bash", args: {} }),
      at(3, "tool.failed", { call_id: "c1", name: "bash" }),
    );
    expect(s.waitingSinceMs).toBeUndefined();
  });

  it("挂起后续跑：新一段的块号从 0 重数，接在前一段后面，不覆盖", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "thinking.delta", { text: "第一段", block: 0 }),
      at(2, "thinking.completed", { block: 0, duration_ms: 1000 }),
      at(3, "run.suspended", { waiting_on: [] }),
      at(9, "run.started"),
      at(10, "thinking.delta", { text: "第二段", block: 0 }),
    );
    expect(s.thinking.map((b) => b.text)).toEqual(["第一段", "第二段"]);
    expect(s.timeline.filter((t) => t.kind === "thinking")).toEqual([
      { kind: "thinking", block: 0 },
      { kind: "thinking", block: 1 },
    ]);
  });

  it("接管：要重做的那次模型调用的思考块丢掉，同一块不出现两遍", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "thinking.delta", { text: "旧的", block: 0 }),
      at(2, "thinking.completed", { block: 0, duration_ms: 1000 }),
      at(3, "tool.started", { call_id: "c1", name: "bash", args: {} }),
      at(4, "tool.completed", { call_id: "c1", name: "bash" }),
      at(5, "thinking.delta", { text: "重做的", block: 1 }),
      at(6, "run.resumed", { reason: "expired", discard_chars: 0, discard_thinking: 1, takeovers: 1 }),
    );
    expect(s.thinking.map((b) => b.text)).toEqual(["旧的"]);
    expect(s.timeline.some((t) => t.kind === "thinking" && t.block === 1)).toBe(false);
  });

  it("CLI 智能体被接管：没有新的 run.started，说过的接着往下写，不重复", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "message.delta", { text: "我去看看", block: 0 }),
      at(2, "tool.started", { call_id: "c1", name: "Bash", args: {} }),
      at(3, "message.delta", { text: "结论", block: 1 }),
      at(4, "run.resumed", { reason: "expired", discard_chars: 0, discard_thinking: 0, takeovers: 1 }),
      at(5, "message.delta", { text: "是这样", block: 1 }),
      at(6, "message.completed", {
        content: [
          { type: "text", text: "我去看看" },
          { type: "text", text: "结论是这样" },
        ],
      }),
      at(7, "run.finished", {}),
    );
    expect(s.blocks).toEqual(["我去看看", "结论是这样"]);
    expect(s.text).toBe("我去看看结论是这样");
    expect(s.status).toBe("succeeded");
  });

  it("工具失败的原因写在结果里时也留下来", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "tool.started", { call_id: "c1", name: "search", args: {} }),
      at(2, "tool.failed", { call_id: "c1", name: "search", result_preview: "参数不是合法的 JSON" }),
    );
    expect(s.toolCalls[0]).toMatchObject({ status: "error", resultPreview: "参数不是合法的 JSON" });
  });

  it("子智能体的思考进它自己的状态，不进主轮次", () => {
    const started = at(0, "run.started");
    const sub: AnyTraceEvent = { ...at(2, "thinking.delta", { text: "子的", block: 0 }, "sub1"), depth: 1 };
    const s = run(started, sub);
    expect(s.thinking).toEqual([]);
    expect(s.subRuns.sub1!.thinking.map((b) => b.text)).toEqual(["子的"]);
  });
});

describe("自己的循环带来的事件", () => {
  let n = 0;
  function at(sec: number, type: string, data: Record<string, unknown> = {}, runId = "r1", depth = 0): AnyTraceEvent {
    n += 1;
    return {
      seq: n,
      thread_seq: n,
      run_id: runId,
      ts: new Date(Date.UTC(2026, 11, 14, 0, 0, sec)).toISOString(),
      depth,
      type,
      data,
    } as AnyTraceEvent;
  }
  const run = (...events: AnyTraceEvent[]) => events.reduce(applyEvent, initialRunState);
  const approval = (id: string, callId: string) => ({ approval_id: id, tool_name: "bash", call_id: callId, args: {} });

  it("说到一半断了：半截话和半截思考收回，重来的那次接在原来的位置，开口以后不再提示重试", () => {
    let s = run(
      at(0, "run.started"),
      at(1, "message.delta", { text: "先看看。", block: 0 }),
      at(2, "tool.started", { call_id: "c1", name: "bash", args: {} }),
      at(3, "tool.completed", { call_id: "c1", name: "bash", outcome: "done" }),
      at(4, "thinking.delta", { text: "半截", block: 0 }),
      at(5, "message.delta", { text: "结论是", block: 1 }),
      at(6, "message.retracted", { block: 1, thinking_from: 0, reason: "interrupted", attempt: 1 }),
    );
    expect(s.text).toBe("先看看。");
    expect(s.thinking).toEqual([]);
    expect(s.retrying).toBe("interrupted");
    expect(s.waitingSinceMs).toBeDefined();
    expect(s.timeline.map((one) => one.kind)).toEqual(["text", "tool"]);

    s = applyEvent(s, at(7, "message.delta", { text: "结论：可以。", block: 1 }));
    expect(s.blocks).toEqual(["先看看。", "结论：可以。"]);
    expect(s.retrying).toBeUndefined();
    expect(s.timeline.map((one) => one.kind)).toEqual(["text", "tool", "text"]);
  });

  it("续跑以后的那一段收回时，只收回这一段的", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "message.delta", { text: "上一段", block: 0 }),
      at(2, "run.suspended", { waiting_on: [] }),
      at(3, "run.started"),
      at(4, "message.delta", { text: "半截", block: 0 }),
      at(5, "message.retracted", { block: 0, thinking_from: 0, reason: "empty" }),
    );
    expect(s.blocks).toEqual(["上一段"]);
  });

  it("插话送到了：按送到的位置排进时间线，同一句不排两遍", () => {
    const taken = { inputs: [{ id: "m2", content: [{ type: "text", text: "只看华东" }] }] };
    const s = run(
      at(0, "run.started"),
      at(1, "message.delta", { text: "我先查。", block: 0 }),
      at(2, "input.taken", taken),
      at(3, "message.delta", { text: "好，只看华东。", block: 1 }),
      at(4, "input.taken", taken),
    );
    expect(s.timeline).toEqual([
      { kind: "text", block: 0 },
      { kind: "input", id: "m2" },
      { kind: "text", block: 1 },
    ]);
    expect(s.inputs.m2!.content).toEqual([{ type: "text", text: "只看华东" }]);
  });

  it("续跑时按还没决定的单子收走审批卡；没带这个字段的不动", () => {
    const waiting = [
      at(0, "run.started", { undecided: [] }),
      at(1, "approval.required", approval("a1", "c1")),
      at(2, "approval.required", approval("a2", "c2")),
    ];
    const left = (s: RunState) => s.pendingApprovals.map((a) => a.approvalId);
    expect(left(run(...waiting, at(3, "run.started", { undecided: ["a2"] })))).toEqual(["a2"]);
    expect(left(run(...waiting, at(3, "run.started")))).toEqual(["a1", "a2"]);
  });

  it("子任务续跑时只收走它自己的审批卡", () => {
    const s = run(
      at(0, "run.started", { undecided: [] }),
      at(1, "approval.required", approval("a1", "c1")),
      at(2, "approval.required", approval("s1", "c9"), "sub1", 1),
      at(3, "run.started", { undecided: [] }, "sub1", 1),
    );
    expect(s.pendingApprovals.map((a) => a.approvalId)).toEqual(["a1"]);
  });

  it("操作有了结果，它的审批就不再等：前一项被拒绝时，后面没决定的一并收走", () => {
    const ask = (id: string, callId: string) => ({ approval_id: id, tool_name: "bash", tool_call_id: callId, args: {}, ordered: true });
    const notRun = (callId: string) => ({ call_id: callId, name: "bash", outcome: "not_run" });
    const waiting = [at(0, "run.started"), at(1, "approval.required", ask("a1", "c1")), at(2, "approval.required", ask("a2", "c2"))];
    const left = (s: RunState) => s.pendingApprovals.map((a) => a.approvalId);
    expect(left(run(...waiting, at(3, "tool.failed", notRun("c1"))))).toEqual(["a2"]);
    expect(left(run(...waiting, at(3, "tool.failed", notRun("c1")), at(3, "tool.failed", notRun("c2"))))).toEqual([]);
    expect(run(...waiting).approvals.every((a) => a.ordered)).toBe(true);

    const child = [at(0, "run.started"), at(1, "approval.required", ask("s1", "c1"), "sub1", 1), at(2, "approval.required", ask("a1", "c1"))];
    expect(left(run(...child, at(3, "tool.completed", { call_id: "c1", name: "bash" }, "sub1", 1)))).toEqual(["a1"]);
    expect(left(run(...child, at(3, "subagent.finished", { subagent_run_id: "c1", call_id: "c1", outcome: "not_run", failed: true })))).toEqual(["s1"]);
  });

  it("结局照事件里写的记：没有执行、不确定是否完成都不算失败", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "tool.started", { call_id: "c1", name: "bash", args: {} }),
      at(2, "tool.failed", { call_id: "c1", name: "bash", outcome: "unknown" }),
      at(3, "tool.started", { call_id: "c2", name: "bash", args: {} }),
      at(4, "tool.failed", { call_id: "c2", name: "bash", outcome: "not_run" }),
    );
    expect(s.toolCalls.map((c) => c.outcome)).toEqual(["unknown", "not_run"]);
  });

  it("接手：没写完的那一步开的单子从页面上拿掉", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "tool.started", { call_id: "c1", name: "bash", args: {} }),
      at(2, "tool.completed", { call_id: "c1", name: "bash", outcome: "done" }),
      at(3, "tool.started", { call_id: "c2", name: "bash", args: {} }),
      at(4, "run.resumed", { reason: "expired", discard_chars: 0, discard_calls: ["c2"], takeovers: 1 }),
    );
    expect(s.toolCalls.map((c) => c.callId)).toEqual(["c1"]);
    expect(s.timeline).toEqual([{ kind: "tool", callId: "c1" }]);
  });

  it("记忆没取到、没通过完成检查都留下来给页面说", () => {
    const s = run(
      at(0, "run.started"),
      at(1, "memory.skipped", { message: "记忆服务没有回应" }),
      at(2, "run.finished", { total_tokens: 1, text_len: 0, unmet: "缺少汇总表" }),
    );
    expect(s.timeline.some((one) => one.kind === "notice")).toBe(true);
    expect(s.unmet).toBe("缺少汇总表");
    expect(s.status).toBe("succeeded");
  });
});

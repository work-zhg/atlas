import { describe, expect, it } from "vitest";

import { askedOf, queuedOf, type Sent } from "../chat/useSent";
import type { Message, Thread } from "../api/types";
import type { AnyTraceEvent } from "./events";
import { loadedLabels, progressOf, progressText } from "./progress";
import { applyEvent, initialRunState, type RunState } from "./run-reducer";

const T0 = Date.UTC(2027, 0, 1);

function play(...events: [sec: number, type: string, data?: Record<string, unknown>][]): RunState {
  return events.reduce((state, [sec, type, data = {}], i) => {
    const ts = new Date(T0 + sec * 1000).toISOString();
    return applyEvent(state, { seq: i + 1, thread_seq: i + 1, run_id: "r1", ts, depth: 0, type, data } as AnyTraceEvent);
  }, initialRunState);
}

const PICKED = {
  stage: "select",
  duration_ms: 1300,
  via: "model",
  skills: [{ slug: "report-dashboards", title: "报表看板", version: 3, tools: 7 }],
  mcp: [{ server: "crm", title: "CRM", tools: 3 }],
};

describe("系统正在做什么", () => {
  it("准备 → 挑选 → 等模型，做到哪步显示哪步", () => {
    const begin = [[0, "run.started"], [0, "stage.started", { stage: "prepare" }]] as [number, string, Record<string, unknown>?][];
    expect(progressOf(play(...begin))).toEqual({ kind: "prepare", sinceMs: T0, total: undefined });
    expect(progressOf(play([0, "run.started"]))?.kind).toBe("prepare");
    expect(progressOf(play([0, "run.started"], [1, "message.delta", { text: "好" }]))).toBeUndefined();

    const picking = [...begin, [1, "stage.started", { stage: "select", total: 86 }]] as typeof begin;
    expect(progressOf(play(...picking))).toEqual({ kind: "select", sinceMs: T0 + 1000, total: 86 });

    const picked = [...picking, [2, "stage.completed", PICKED]] as typeof begin;
    expect(progressOf(play(...picked))?.kind).toBe("prepare");

    const ready = [...picked, [3, "stage.completed", { stage: "prepare", duration_ms: 3000 }]] as typeof begin;
    expect(progressOf(play(...ready))).toEqual({ kind: "model", sinceMs: T0 + 3000 });

    expect(progressOf(play(...ready, [5, "thinking.delta", { text: "想" }]))).toBeUndefined();
    expect(progressOf(play(...ready, [5, "run.failed", { message: "x" }]))).toBeUndefined();
  });

  it("挑中的留在回答里，同一个技能不再提第二次；没挑中的不提", () => {
    const state = play([0, "run.started"], [1, "stage.completed", PICKED], [2, "skill.loaded", { slug: "report-dashboards", version: 3, call_id: "c1" }], [3, "skill.loaded", { slug: "wiki", version: 1, call_id: "c2" }]);
    expect(state.notices.map((n) => n.type)).toEqual(["stage.completed", "skill.loaded"]);
    expect(state.timeline.map((i) => i.kind)).toEqual(["notice", "notice"]);
    expect(loadedLabels(PICKED as never)).toEqual(["报表看板", "CRM · 3 个工具"]);

    const none = play([0, "run.started"], [1, "stage.completed", { stage: "select", duration_ms: 3000, via: "keyword", skills: [], mcp: [] }]);
    expect(none.notices).toEqual([]);
  });

  it("工具跑起来以前在启动运行环境；中途失败、续跑都不留下上一步", () => {
    const calling = [[0, "run.started"], [1, "tool.started", { call_id: "c1", name: "execute" }], [1, "stage.started", { stage: "sandbox" }]] as [number, string, Record<string, unknown>?][];
    expect(progressOf(play(...calling))?.kind).toBe("sandbox");
    expect(progressOf(play(...calling, [9, "stage.completed", { stage: "sandbox", duration_ms: 8000 }]))).toBeUndefined();
    expect(play(...calling, [9, "run.cancelled"]).stages).toEqual([]);
    expect(progressOf(play(...calling, [9, "run.suspended", { waiting_on: [] }], [20, "run.started"]))).toMatchObject({ kind: "prepare", sinceMs: T0 + 20_000 });
  });

  it("说完以后在检查完成标准；没通过要接着做，又回到等模型", () => {
    const answered = [[0, "run.started"], [1, "stage.completed", { stage: "prepare", duration_ms: 1 }], [1, "message.delta", { text: "做完了" }], [2, "stage.started", { stage: "finish" }]] as [number, string, Record<string, unknown>?][];
    expect(progressOf(play(...answered))).toEqual({ kind: "finish", sinceMs: T0 + 2000, total: undefined });
    expect(progressText({ kind: "finish", sinceMs: 0 }, 400)).toBe("正在检查完成标准…");
    const checked = [...answered, [4, "stage.completed", { stage: "finish", duration_ms: 2000 }]] as typeof answered;
    expect(progressOf(play(...checked))).toMatchObject({ kind: "model", sinceMs: T0 + 4000 });
    expect(progressOf(play(...checked, [5, "run.finished"]))).toBeUndefined();
  });

  it("满 1 秒才显示秒数，等模型超过 10 秒换一句", () => {
    expect(progressText({ kind: "select", sinceMs: 0, total: 86 }, 400)).toBe("正在从 86 个技能和工具中挑选…");
    expect(progressText({ kind: "model", sinceMs: 0 }, 2300)).toBe("正在等待模型回复… 2 秒");
    expect(progressText({ kind: "model", sinceMs: 0 }, 12_000)).toBe("模型响应较慢，仍在等待… 12 秒");
    expect(progressText({ kind: "someday", sinceMs: 0 }, 0)).toBe("正在准备对话…");
  });
});

describe("排队", () => {
  const sent: Sent = { threadId: "t1", content: [{ type: "text", text: "再查一下" }], after: "a1", runId: "r2", atMs: T0 };
  const last = (id: string, status: string) => ({ id, status }) as Thread["last_run"];

  it("发出去还没轮到就是排队；轮到了、没轮到就取消了都不再显示", () => {
    expect(queuedOf(sent, last("r1", "succeeded"), "r1", 0)).toEqual({ kind: "queue", sinceMs: T0 });
    expect(queuedOf(sent, last("r2", "running"), "r2", 0)).toBeUndefined();
    expect(queuedOf(sent, last("r2", "cancelled"), "r1", 0)).toBeUndefined();
  });

  it("刚点发送，服务器还没收下，就显示正在发送", () => {
    expect(queuedOf({ ...sent, runId: undefined }, last("r1", "succeeded"), "r1", 0)).toEqual({ kind: "send", sinceMs: T0 });
    expect(queuedOf({ ...sent, runId: undefined }, undefined, undefined, 0)).toEqual({ kind: "send", sinceMs: T0 });
  });

  it("自己发的话马上显示，消息列表里有了就不再另外显示", () => {
    const one = (id: string, role: Message["role"]) => ({ id, role }) as Message;
    const before = [one("u1", "user"), one("a1", "assistant")];
    expect(askedOf(sent, before)).toMatchObject({ role: "user", content: sent.content });
    expect(askedOf(sent, [...before, one("a2", "assistant")])).toBeDefined();
    expect(askedOf(sent, [...before, one("u2", "user")])).toBeUndefined();
    expect(askedOf({ ...sent, after: undefined }, [])).toBeDefined();
    expect(askedOf({ ...sent, after: undefined }, [one("u1", "user")])).toBeUndefined();
    expect(askedOf(undefined, before)).toBeUndefined();
  });

  it("刷新页面以后按对话里最近一次的状态判断", () => {
    expect(queuedOf(undefined, last("r2", "queued"), "r1", T0)).toEqual({ kind: "queue", sinceMs: T0 });
    expect(queuedOf(undefined, last("r2", "running"), undefined, T0)).toBeUndefined();
    expect(queuedOf(undefined, undefined, undefined, T0)).toBeUndefined();
  });
});

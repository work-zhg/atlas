import { describe, expect, it } from "vitest";

import { endedWithoutAnswer, timelineEntries } from "./conversation";
import type { AnyTraceEvent, TaskDraft, TaskNotice } from "./events";
import { applyEvent, initialRunState, type RunState } from "./run-reducer";

const NOTICE: TaskNotice = { title: "有 2 条新回复", body: "张三、李四", key: "a", state: "kept" };

const DRAFT: TaskDraft = {
  id: "0b2f0c1e-6a53-4a1e-9a55-2f6a5a9b6d01",
  agent_id: "a1",
  device_id: null,
  name: "每日简报",
  instructions: "整理昨天的新闻",
  time: { kind: "calendar", at: ["09:00"], weekdays: [1, 2, 3, 4, 5], day_of_month: null },
  timezone: "Asia/Shanghai",
  every_run: true,
  assumed: [],
  next: ["2027-01-01T01:00:00Z"],
};

let seq = 0;
function ev(type: string, data: Record<string, unknown>): AnyTraceEvent {
  seq += 1;
  return { seq, thread_seq: seq, run_id: "r1", ts: "2026-12-31T00:00:00Z", depth: 0, type, data } as AnyTraceEvent;
}

function feed(...events: AnyTraceEvent[]): RunState {
  return events.reduce((state, e) => applyEvent(state, e), initialRunState);
}

function called(id: string, name: string, artifact?: Record<string, unknown>): AnyTraceEvent[] {
  return [
    ev("tool.started", { call_id: id, name, args: {} }),
    ev("tool.completed", { call_id: id, status: "success", artifact }),
  ];
}

describe("通知和定时任务草稿单独成一项", () => {
  it("出现在调用的位置，前后的步骤照常分组", () => {
    const state = feed(
      ...called("c1", "read_file"),
      ...called("c2", "notify_me", { notice: NOTICE }),
      ...called("c3", "read_file"),
      ...called("c4", "propose_task", { task_draft: DRAFT }),
    );
    const entries = timelineEntries(state);
    expect(entries.map((e) => e.kind)).toEqual(["steps", "taskNotice", "steps", "taskDraft"]);
    const [, notice, , draft] = entries;
    expect(notice?.kind === "taskNotice" && notice.notice).toEqual(NOTICE);
    expect(draft?.kind === "taskDraft" && draft.draft.id).toBe(DRAFT.id);
    expect(new Set(entries.map((e) => e.key)).size).toBe(entries.length);
  });

  it("工具报错的留在步骤里", () => {
    const state = feed(
      ev("tool.started", { call_id: "c1", name: "notify_me", args: {} }),
      ev("tool.failed", { call_id: "c1", error: "这次运行已经结束", artifact: { notice: { ...NOTICE, state: "closed" } } }),
    );
    expect(timelineEntries(state).map((e) => e.kind)).toEqual(["steps"]);
  });
});

describe("运行成功但没有文字回答", () => {
  const unanswered = (name: string, artifact?: Record<string, unknown>) =>
    endedWithoutAnswer(feed(...called("c1", name, artifact), ev("run.finished", {})));

  it("给了草稿或通知，不算没有回答", () => {
    expect(unanswered("read_file")).toBe(true);
    expect(unanswered("propose_task", { task_draft: DRAFT })).toBe(false);
    expect(unanswered("notify_me", { notice: NOTICE })).toBe(false);
  });
});

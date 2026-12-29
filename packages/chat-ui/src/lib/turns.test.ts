import { expect, it } from "vitest";

import type { ConversationEntry } from "./conversation";
import { byTurn, LIVE_TURN } from "./turns";

const at = (minute: number) => new Date(Date.UTC(2026, 11, 29, 9, minute)).toISOString();
const entry = (kind: "user" | "assistant", id: string, minute: number) => ({ kind, message: { id, created_at: at(minute) } }) as ConversationEntry;
const talk = [entry("user", "u1", 0), entry("assistant", "a1", 5), entry("user", "u2", 10), entry("assistant", "a2", 15), entry("user", "u3", 20)];
const placed = (minutes: number[], plan = { entries: talk, showLive: false }, hasEarlier = false) =>
  Object.fromEntries([...byTurn(minutes.map((m) => ({ at: at(m) })), plan, hasEarlier)].map(([turn, items]) => [turn, items.map((i) => i.at)]));

it("放在提出要求的那一轮回复下面", () => {
  expect(placed([3, 4, 12])).toEqual({ a1: [at(3), at(4)], a2: [at(12)] });
});

it("还在进行的放在正在写的回复下面；没有回复的放在要求下面", () => {
  expect(placed([22], { entries: talk, showLive: true })).toEqual({ [LIVE_TURN]: [at(22)] });
  expect(placed([22])).toEqual({ u3: [at(22)] });
});

it("更早的消息还没加载，先不显示", () => {
  const recent = talk.slice(2);
  expect(placed([3], { entries: recent, showLive: false }, true)).toEqual({});
  expect(placed([3], { entries: recent, showLive: false })).toEqual({ a2: [at(3)] });
  expect(placed([3], { entries: [], showLive: false })).toEqual({});
});

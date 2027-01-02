import type { ChatRef } from "@atlas/web-core";

import { t } from "../i18n";
import type { Message } from "../api/types";
import { cardOf, type ToolCard } from "./cards";
import { isStreamDone, orphanSubRuns, type PendingApproval, type RunState, type SubagentRun, type TimelineItem, type ToolCall } from "./run-reducer";

export function blocksOf(content: Message["content"]): string[] {
  return content
    .filter((b) => b.type === "text" && typeof b.text === "string")
    .map((b) => b.text as string)
    .filter((t) => t.length > 0);
}

export function textOf(content: Message["content"]): string {
  return blocksOf(content).join("");
}

export function refsOf(content: Message["content"]): ChatRef[] {
  return content.filter((b) => b.type === "reference").map(({ type: _, ...ref }) => ref as unknown as ChatRef);
}

export function withText(content: Message["content"], text: string): Message["content"] {
  return [{ type: "text", text }, ...content.filter((b) => b.type !== "text")];
}

export type Said = { kind: "text"; text: string } | { kind: "input"; message: Message };

export type ConversationEntry =
  | { kind: "user"; message: Message; text: string; refs: ChatRef[] }
  | {
      kind: "assistant";
      message: Message;
      blocks: string[];
      said: Said[];
      feedbackMessageId: string;
      traceEnabled: boolean;
      useLiveFallback: boolean;
      canRegenerate: boolean;
    };

export interface ConversationPlan {
  entries: ConversationEntry[];
  showLive: boolean;
  turnOver: boolean;
}

export function interjectionsIn(messages: Message[]): Set<string> {
  const answered = new Set(messages.flatMap((m) => (m.role === "assistant" && m.run_id ? [m.run_id] : [])));
  const asked = new Set<string>();
  const out = new Set<string>();
  for (const m of messages) {
    if (m.role !== "user" || !m.run_id) continue;
    if (asked.has(m.run_id) && answered.has(m.run_id)) out.add(m.id);
    asked.add(m.run_id);
  }
  return out;
}

export function planConversation(
  messages: Message[],
  live: RunState | undefined,
  liveRunId: string | undefined,
): ConversationPlan {
  const persisted = liveRunId ? messages.some((m) => m.run_id === liveRunId && m.role === "assistant") : false;
  const turnOver = live ? isStreamDone(live.status) : false;
  const showLive = Boolean(live) && live!.status !== "idle" && !(persisted && turnOver);
  const liveBlocks = new Set(showLive && live ? live.blocks.filter((b) => b.length > 0) : []);
  const coveredByLive = (m: Message): boolean => {
    if (!showLive || m.role !== "assistant" || m.run_id !== liveRunId) return false;
    return blocksOf(m.content).every((b) => liveBlocks.has(b));
  };
  const interjected = interjectionsIn(messages);
  const heardLive = (m: Message): boolean => showLive && m.role === "user" && Boolean(live?.inputs[m.id]);
  const shown = messages.filter((m) => !coveredByLive(m) && !heardLive(m));
  const runOf = (m: Message) => m.run_id ?? m.id;
  const firstOfRun = new Map<string, string>();
  const lastOfRun = new Map<string, string>();
  const runBlocks = new Map<string, string[]>();
  const runSaid = new Map<string, Said[]>();
  const say = (run: string, said: Said[]) => runSaid.set(run, [...(runSaid.get(run) ?? []), ...said]);
  for (const m of shown) {
    const run = runOf(m);
    if (interjected.has(m.id)) say(run, [{ kind: "input", message: m }]);
    if (m.role !== "assistant") continue;
    say(run, blocksOf(m.content).map((text) => ({ kind: "text", text })));
    if (!firstOfRun.has(run)) firstOfRun.set(run, m.id);
    lastOfRun.set(run, m.id);
    runBlocks.set(run, [...(runBlocks.get(run) ?? []), ...blocksOf(m.content)]);
  }
  const lastAnswer = [...shown].reverse().find((m) => m.role === "assistant");
  const tracedRuns = new Set<string>();

  const entries: ConversationEntry[] = [];
  for (const m of shown) {
    if (interjected.has(m.id) && firstOfRun.has(runOf(m))) continue;
    if (m.role === "user") {
      entries.push({ kind: "user", message: m, text: textOf(m.content), refs: refsOf(m.content) });
      continue;
    }
    const run = runOf(m);
    if (firstOfRun.get(run) !== m.id) continue;
    let traceEnabled = false;
    if (m.run_id && !(m.run_id === liveRunId && !turnOver) && !tracedRuns.has(m.run_id)) {
      tracedRuns.add(m.run_id);
      traceEnabled = true;
    }
    entries.push({
      kind: "assistant",
      message: m,
      blocks: runBlocks.get(run) ?? [],
      said: runSaid.get(run) ?? [],
      feedbackMessageId: lastOfRun.get(run) ?? m.id,
      traceEnabled,
      useLiveFallback: Boolean(m.run_id && m.run_id === liveRunId && turnOver),
      canRegenerate: Boolean(lastAnswer && runOf(lastAnswer) === run && !showLive),
    });
  }
  return { entries, showLive, turnOver };
}

export type TimelineEntry =
  | { kind: "steps"; key: string; calls: ToolCall[] }
  | ({ key: string; call: ToolCall } & ToolCard)
  | { kind: "item"; key: string; item: TimelineItem; isLast: boolean }
  | { kind: "orphan"; key: string; run: SubagentRun; sub: RunState };

const ORPHAN_STATUS: Record<RunState["status"], SubagentRun["status"]> = {
  idle: "running",
  running: "running",
  suspended: "running",
  succeeded: "ok",
  failed: "error",
  cancelled: "error",
};

const CARD_KINDS = new Set(["question", "takeover"]);

export function awaitsConfirm(callId: string, state: RunState, root: RunState): boolean {
  const approval = state.approvals.find((a) => a.toolCallId === callId);
  if (!approval) return false;
  return root.pendingApprovals.some((p) => p.approvalId === approval.approvalId) || orderOf(approval, state, root).behind;
}

function asSeen(call: ToolCall, state: RunState, root: RunState): ToolCall {
  return call.status === "running" && awaitsConfirm(call.callId, state, root) ? { ...call, held: true } : call;
}

export function timelineEntries(state: RunState, root: RunState = state): TimelineEntry[] {
  const last = state.timeline.length - 1;
  const out: TimelineEntry[] = [];
  let group: ToolCall[] = [];
  const flush = () => {
    if (group.length) out.push({ kind: "steps", key: `steps:${group[0]!.callId}`, calls: group });
    group = [];
  };
  state.timeline.forEach((item, i) => {
    if (item.kind === "tool") {
      if (state.approvals.some((a) => CARD_KINDS.has(a.kind) && a.toolCallId === item.callId)) return;
      const call = state.toolCalls.find((c) => c.callId === item.callId);
      if (!call) return;
      const card = cardOf(call);
      if (card) {
        flush();
        out.push({ ...card, key: `${card.kind}:${call.callId}`, call });
        return;
      }
      group.push(asSeen(call, state, root));
      return;
    }
    flush();
    out.push({ kind: "item", key: itemKey(item), item, isLast: i === last });
  });
  flush();

  if (state === root) {
    for (const id of orphanSubRuns(root)) {
      const sub = root.subRuns[id]!;
      const run: SubagentRun = {
        runId: id,
        name: sub.meta?.agent_name || t("subAgent.defaultName"),
        task: "",
        status: ORPHAN_STATUS[sub.status],
      };
      out.push({ kind: "orphan", key: `orphan:${id}`, run, sub });
    }
  }
  return out;
}

export function itemKey(item: TimelineItem): string {
  switch (item.kind) {
    case "text":
      return `text:${item.block}`;
    case "thinking":
      return `thinking:${item.block}`;
    case "input":
      return `input:${item.id}`;
    case "tool":
      return `tool:${item.callId}`;
    case "subagent":
      return `subagent:${item.runId}`;
    case "approval":
      return `approval:${item.approvalId}`;
    case "compaction":
      return `compaction:${item.seq}`;
    case "mode":
      return `mode:${item.runId}`;
    case "notice":
      return `notice:${item.seq}`;
    case "todos":
      return "todos";
  }
}

export type WaitsFor = "answer" | "decision";

export function waitsFor(pending: PendingApproval[]): WaitsFor | undefined {
  const first = pending[0];
  return first && (first.kind === "question" ? "answer" : "decision");
}

export interface ApprovalOrder {
  behind: boolean;
  notRun: boolean;
  afterFailure: boolean;
  following: number;
}

function endOf(live: RunState, { toolCallId }: PendingApproval): ToolCall | SubagentRun | undefined {
  const end = live.toolCalls.find((c) => c.callId === toolCallId) ?? live.subagents.find((s) => s.runId === toolCallId);
  return end?.status === "running" ? undefined : end;
}

function askedTogether(live: RunState, { approvalId }: PendingApproval): [before: PendingApproval[], after: PendingApproval[]] {
  const at = live.timeline.findIndex((item) => item.kind === "approval" && item.approvalId === approvalId);
  const run = (items: TimelineItem[]) => {
    const stop = items.findIndex((item) => item.kind !== "approval");
    const ids = new Set((stop < 0 ? items : items.slice(0, stop)).flatMap((item) => (item.kind === "approval" ? [item.approvalId] : [])));
    return live.approvals.filter((a) => ids.has(a.approvalId));
  };
  return at < 0 ? [[], []] : [run(live.timeline.slice(0, at).reverse()), run(live.timeline.slice(at + 1))];
}

export function orderOf(approval: PendingApproval, live: RunState, root: RunState): ApprovalOrder {
  const end = endOf(live, approval);
  const notRun = end?.outcome === "not_run";
  if (!approval.ordered) return { behind: false, notRun, afterFailure: false, following: 0 };
  const [before, after] = askedTogether(live, approval);
  const stopped = live.status === "cancelled" || live.status === "failed";
  return {
    behind: !end && before.some((a) => root.pendingApprovals.some((p) => p.approvalId === a.approvalId)),
    notRun,
    afterFailure: notRun && !stopped && before.some((a) => a.ordered && endOf(live, a)?.status === "error"),
    following: after.filter((a) => a.ordered && !endOf(live, a)).length,
  };
}

export function endedWithoutAnswer(state: RunState): boolean {
  if (state.status !== "succeeded") return false;
  if (state.text.trim() || state.blocks.some((b) => b.trim())) return false;
  return !state.toolCalls.some((c) => cardOf(c));
}

export function waitingSince(live: RunState): number | undefined {
  if (live.status !== "running" || live.waitingSinceMs === undefined) return undefined;
  if (live.thinking.some((b) => b.active)) return undefined;
  if (live.toolCalls.some((t) => t.status === "running") || live.pendingApprovals.length > 0) return undefined;
  return live.waitingSinceMs;
}

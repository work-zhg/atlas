import { t } from "../i18n";
import {
  EventType,
  type AgentModeData,
  type AnyTraceEvent,
  type ContentBlock,
  type ContextClearedData,
  type ContextCompactedData,
  type ContextUsageData,
  type FileWrittenData,
  type McpToolDriftData,
  type McpToolSkippedData,
  type KnowledgeSkippedData,
  type MemorySkippedData,
  type CallOutcome,
  type InputTakenData,
  type MessageRetractedData,
  type RunFinishedData,
  type TakenInput,
  type StageCompletedData,
  type StageStartedData,
  type SkillLoadedData,
  type SkillSkippedData,
  type MessageCompletedData,
  type MessageDeltaData,
  type RunFailedData,
  type RunResumedData,
  type ApprovalMode,
  type ApprovalRequiredData,
  type QuestionAnsweredData,
  type TakeoverSettledData,
  type RunStartedData,
  type RunSuspendedData,
  type SubagentStartedData,
  type ThinkingCompletedData,
  type Todo,
  type ToolArtifact,
  type TodosUpdatedData,
  type ToolCompletedData,
  type ToolFailedData,
  type ToolStartedData,
  type ToolUpdatedData,
  type UsageUpdatedData,
} from "./events";

export type StreamStatus =
  | "idle"
  | "running"
  | "suspended"
  | "succeeded"
  | "failed"
  | "cancelled";

export interface ToolCall {
  callId: string;
  name: string;
  argsPreview?: string;
  args?: unknown;
  status: "running" | "ok" | "error";
  outcome?: CallOutcome;
  held?: boolean;
  durationMs?: number;
  resultPreview?: string;
  result?: unknown;
  artifact?: ToolArtifact;
  error?: string;
  errorKind?: string;
  deniedReason?: string;
  fallbackApplied?: boolean;
  mcp?: { server: string; tool: string };
  depth: number;
}

export interface FileEntry {
  path: string;
  sizeBytes?: number;
  digest?: string;
  deleted?: boolean;
}

export interface Usage {
  inputTokens?: number;
  outputTokens?: number;
  cacheRead?: number;
  cacheWrite?: number;
  totalTokens?: number;
  thinkingOccurred?: boolean;
}

export interface SubagentRun {
  runId: string;
  name: string;
  title?: string;
  task: string;
  status: "running" | "ok" | "error";
  outcome?: CallOutcome;
  result?: string;
  durationMs?: number;
}

export interface PendingApproval {
  approvalId: string;
  kind: "tool" | "plan" | "question" | "takeover";
  toolCallId?: string;
  toolName: string;
  args: unknown;
  reason: string;
  executionModes: ApprovalMode[];
  acceptsFeedback: boolean;
  ordered?: boolean;
  runId?: string;
}

export interface ThinkingBlock {
  text: string;
  startedAtMs: number;
  durationMs?: number;
  active: boolean;
  redacted?: boolean;
}

export type TimelineItem =
  | { kind: "text"; block: number }
  | { kind: "input"; id: string }
  | { kind: "thinking"; block: number }
  | { kind: "tool"; callId: string }
  | { kind: "subagent"; runId: string }
  | { kind: "approval"; approvalId: string }
  | { kind: "todos" }
  | { kind: "compaction"; seq: number }
  | { kind: "mode"; runId: string }
  | { kind: "notice"; seq: number };

export interface Stage {
  name: string;
  total?: number;
  sinceMs: number;
}

export type Notice =
  | { seq: number; type: "stage.completed"; data: StageCompletedData }
  | { seq: number; type: "skill.loaded"; data: SkillLoadedData }
  | { seq: number; type: "skill.skipped"; data: SkillSkippedData }
  | { seq: number; type: "mcp.tool_drift"; data: McpToolDriftData }
  | { seq: number; type: "mcp.tool_skipped"; data: McpToolSkippedData }
  | { seq: number; type: "knowledge.skipped"; data: KnowledgeSkippedData }
  | { seq: number; type: "memory.skipped"; data: MemorySkippedData };

export interface CompactionMark {
  seq: number;
  variant?: "compacted" | "cleared";
  messagesSummarized: number;
  tokensBefore: number;
  tokensAfter: number;
  summary: string;
  degraded: boolean;
  reason?: string;
  restoredFiles?: string[];
  cleared?: number;
  tokensFreed?: number;
}

export interface RunState {
  status: StreamStatus;
  text: string;
  blocks: string[];
  todos: Todo[];
  toolCalls: ToolCall[];
  files: FileEntry[];
  subagents: SubagentRun[];
  usage: Usage;
  subRuns: Record<string, RunState>;
  subRunOf: Record<string, string>;
  activeRunId?: string;
  lastSeq: number;
  missingSeqs: number[];
  meta?: RunStartedData;
  error?: { kind: string; message: string; partialText?: string };
  compactions: CompactionMark[];
  contextUsage?: ContextUsageData;
  notices: Notice[];
  pendingApprovals: PendingApproval[];
  approvals: PendingApproval[];
  answers: Record<string, QuestionAnsweredData>;
  takeovers: Record<string, TakeoverSettledData>;
  timeline: TimelineItem[];
  modes: Record<string, AgentModeData>;
  blockOffset: number;
  thinking: ThinkingBlock[];
  thinkingOffset: number;
  waitingSinceMs?: number;
  stages: Stage[];
  generatedTitle?: string;
  inputs: Record<string, TakenInput>;
  retrying?: string;
  unmet?: string;
  content?: ContentBlock[];
}

export const initialRunState: RunState = {
  status: "idle",
  text: "",
  blocks: [],
  todos: [],
  toolCalls: [],
  files: [],
  subagents: [],
  usage: {},
  subRuns: {},
  subRunOf: {},
  lastSeq: 0,
  missingSeqs: [],
  compactions: [],
  notices: [],
  pendingApprovals: [],
  approvals: [],
  answers: {},
  takeovers: {},
  timeline: [],
  modes: {},
  blockOffset: 0,
  thinking: [],
  thinkingOffset: 0,
  stages: [],
  inputs: {},
};

function sameItem(a: TimelineItem, b: TimelineItem): boolean {
  if (a.kind !== b.kind) return false;
  switch (a.kind) {
    case "text":
    case "thinking":
      return a.block === (b as typeof a).block;
    case "tool":
      return a.callId === (b as typeof a).callId;
    case "input":
      return a.id === (b as typeof a).id;
    case "subagent":
      return a.runId === (b as typeof a).runId;
    case "approval":
      return a.approvalId === (b as typeof a).approvalId;
    case "compaction":
      return a.seq === (b as typeof a).seq;
    case "mode":
      return a.runId === (b as typeof a).runId;
    case "notice":
      return a.seq === (b as typeof a).seq;
    case "todos":
      return true;
  }
}

function withMode(base: RunState, runId: string, mode: AgentModeData): RunState {
  return {
    ...base,
    modes: { ...base.modes, [runId]: mode },
    timeline: appendOnce(base.timeline, { kind: "mode", runId }),
  };
}

function appendOnce(timeline: TimelineItem[], item: TimelineItem): TimelineItem[] {
  return timeline.some((t) => sameItem(t, item)) ? timeline : [...timeline, item];
}

function tsOf(event: AnyTraceEvent): number {
  const t = Date.parse(event.ts);
  return Number.isNaN(t) ? Date.now() : t;
}

function sealThinking(blocks: ThinkingBlock[], atMs: number): ThinkingBlock[] {
  if (!blocks.some((b) => b.active)) return blocks;
  return blocks.map((b) =>
    b.active ? { ...b, active: false, durationMs: b.durationMs ?? Math.max(0, atMs - b.startedAtMs) } : b,
  );
}

function settled(base: RunState, event: AnyTraceEvent): RunState {
  return { ...base, thinking: sealThinking(base.thinking, tsOf(event)), waitingSinceMs: undefined, retrying: undefined };
}

function preparing(event: AnyTraceEvent): Stage {
  return { name: PREPARE, sinceMs: tsOf(event) };
}

function ended(base: RunState, event: AnyTraceEvent): RunState {
  return { ...settled(base, event), stages: [] };
}

function withNotice(base: RunState, event: AnyTraceEvent): RunState {
  const notice = { seq: event.thread_seq, type: event.type, data: event.data } as unknown as Notice;
  return {
    ...base,
    notices: [...base.notices, notice],
    timeline: appendOnce(base.timeline, { kind: "notice", seq: event.thread_seq }),
  };
}

function alreadyShown(base: RunState, loaded: SkillLoadedData): boolean {
  return base.notices.some((n) => n.type === "stage.completed" && n.data.skills?.some((s) => s.slug === loaded.slug));
}

function withoutLastThinking(base: RunState, n: number): RunState {
  const keep = Math.max(base.thinkingOffset, base.thinking.length - n);
  if (n <= 0 || keep >= base.thinking.length) return base;
  return {
    ...base,
    thinking: base.thinking.slice(0, keep),
    timeline: base.timeline.filter((t) => t.kind !== "thinking" || t.block < keep),
  };
}

function retracted(base: RunState, back: MessageRetractedData, event: AnyTraceEvent): RunState {
  const block = base.blockOffset + back.block;
  const thought = base.thinkingOffset + back.thinking_from;
  const blocks = base.blocks.slice(0, block);
  return {
    ...base,
    blocks,
    text: blocks.join(""),
    thinking: base.thinking.slice(0, thought),
    timeline: base.timeline.filter(
      (one) => !(one.kind === "text" && one.block >= block) && !(one.kind === "thinking" && one.block >= thought),
    ),
    waitingSinceMs: tsOf(event),
    retrying: back.reason,
  };
}

function withoutCalls(base: RunState, ids: string[]): RunState {
  if (ids.length === 0) return base;
  const gone = new Set(ids);
  return {
    ...base,
    toolCalls: base.toolCalls.filter((c) => !gone.has(c.callId)),
    subagents: base.subagents.filter((s) => !gone.has(s.runId)),
    timeline: base.timeline.filter(
      (one) => !(one.kind === "tool" && gone.has(one.callId)) && !(one.kind === "subagent" && gone.has(one.runId)),
    ),
  };
}

function withInputs(base: RunState, taken: TakenInput[], event: AnyTraceEvent): RunState {
  return {
    ...settled(base, event),
    inputs: { ...base.inputs, ...Object.fromEntries(taken.map((one) => [one.id, one])) },
    timeline: taken.reduce((now, one) => appendOnce(now, { kind: "input", id: one.id }), base.timeline),
    waitingSinceMs: tsOf(event),
  };
}

function stillUndecided(list: PendingApproval[], runId: string, undecided: string[] | undefined): PendingApproval[] {
  return undecided ? list.filter((a) => a.runId !== runId || undecided.includes(a.approvalId)) : list;
}

function awaitModel(base: RunState, event: AnyTraceEvent): RunState {
  const busy = base.toolCalls.some((t) => t.status === "running") || base.pendingApprovals.length > 0;
  return busy || base.status !== "running" ? base : { ...base, waitingSinceMs: tsOf(event) };
}

function approvalOf(a: ApprovalRequiredData): Omit<PendingApproval, "runId"> {
  return {
    approvalId: a.approval_id,
    kind: a.approval_kind ?? "tool",
    toolCallId: a.tool_call_id,
    toolName: a.tool_name,
    args: a.args,
    reason: a.reason ?? "",
    executionModes: a.execution_modes ?? [],
    acceptsFeedback: a.accepts_feedback ?? false,
    ordered: a.ordered ?? false,
  };
}

function withAnswer(base: RunState, answered: QuestionAnsweredData): RunState {
  return {
    ...base,
    answers: { ...base.answers, [answered.approval_id]: answered },
    pendingApprovals: base.pendingApprovals.filter((a) => a.approvalId !== answered.approval_id),
  };
}

function withTakeover(base: RunState, settled: TakeoverSettledData): RunState {
  return {
    ...base,
    takeovers: { ...base.takeovers, [settled.approval_id]: settled },
    pendingApprovals: base.pendingApprovals.filter((a) => a.approvalId !== settled.approval_id),
  };
}

function withApproval(base: RunState, approval: PendingApproval): RunState {
  if (base.approvals.some((a) => a.approvalId === approval.approvalId)) return base;
  return {
    ...base,
    approvals: [...base.approvals, approval],
    pendingApprovals: [...base.pendingApprovals, approval],
    timeline: appendOnce(base.timeline, { kind: "approval", approvalId: approval.approvalId }),
  };
}

function upsertSubagent(
  list: SubagentRun[],
  runId: string,
  patch: Partial<SubagentRun>,
): SubagentRun[] {
  const i = list.findIndex((s) => s.runId === runId);
  if (i === -1) {
    return [...list, { runId, name: t("subAgent.defaultName"), task: "", status: "running", ...patch }];
  }
  const next = [...list];
  next[i] = { ...next[i]!, ...patch };
  return next;
}

function definedOnly<T extends object>(patch: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(patch).filter(([, v]) => v !== undefined),
  ) as Partial<T>;
}

function upsertTool(list: ToolCall[], callId: string, patch: Partial<ToolCall>): ToolCall[] {
  const clean = definedOnly(patch);
  const i = list.findIndex((t) => t.callId === callId);
  if (i === -1) {
    return [
      ...list,
      { callId, name: patch.name ?? t("run.unknownTool"), status: "running", depth: 0, ...clean },
    ];
  }
  const next = [...list];
  next[i] = { ...next[i]!, ...clean };
  return next;
}

function withoutApprovalsOf(list: PendingApproval[], runId: string): PendingApproval[] {
  return list.filter((a) => a.runId !== runId);
}

function withoutCall(list: PendingApproval[], event: AnyTraceEvent): PendingApproval[] {
  const { call_id, suspended } = event.data as { call_id?: string; suspended?: boolean };
  if (suspended) return list;
  const left = list.filter((a) => a.runId !== event.run_id || !a.toolCallId || a.toolCallId !== call_id);
  return left.length === list.length ? list : left;
}

function applySubEvent(base: RunState, event: AnyTraceEvent): RunState {
  const sub = applyRunEvent(base.subRuns[event.run_id] ?? initialRunState, event);
  const next = { ...base, subRuns: { ...base.subRuns, [event.run_id]: sub } };

  switch (event.type) {
    case EventType.RunStarted: {
      const { undecided } = event.data as unknown as RunStartedData;
      return { ...next, pendingApprovals: stillUndecided(base.pendingApprovals, event.run_id, undecided) };
    }

    case EventType.ApprovalRequired: {
      const id = (event.data as ApprovalRequiredData).approval_id;
      const approval = sub.approvals.find((a) => a.approvalId === id);
      if (!approval || base.pendingApprovals.some((a) => a.approvalId === id)) return next;
      return { ...next, pendingApprovals: [...base.pendingApprovals, approval] };
    }

    case EventType.QuestionAnswered:
    case EventType.TakeoverSettled: {
      const id = (event.data as QuestionAnsweredData | TakeoverSettledData).approval_id;
      return { ...next, pendingApprovals: base.pendingApprovals.filter((a) => a.approvalId !== id) };
    }

    case EventType.ToolCompleted:
    case EventType.ToolFailed:
    case EventType.SubagentFinished:
      return { ...next, pendingApprovals: withoutCall(base.pendingApprovals, event) };

    case EventType.RunFinished:
    case EventType.RunFailed:
    case EventType.RunCancelled:
      return { ...next, pendingApprovals: withoutApprovalsOf(base.pendingApprovals, event.run_id) };

    default:
      return next;
  }
}

export function orphanSubRuns(root: RunState): string[] {
  const states = [root, ...Object.values(root.subRuns)];
  const awaiting = states.some((s) =>
    s.subagents.some((c) => c.status === "running" && !s.subRunOf[c.runId]),
  );
  if (awaiting) return [];
  const mapped = new Set(states.flatMap((s) => Object.values(s.subRunOf)));
  return Object.keys(root.subRuns).filter((id) => !mapped.has(id));
}

function settleSubagents(list: SubagentRun[], status: SubagentRun["status"]): SubagentRun[] {
  return list.some((s) => s.status === "running")
    ? list.map((s) => (s.status === "running" ? { ...s, status } : s))
    : list;
}

function upsertFile(list: FileEntry[], entry: FileEntry): FileEntry[] {
  const i = list.findIndex((f) => f.path === entry.path);
  if (i === -1) return [...list, entry];
  const next = [...list];
  next[i] = { ...next[i]!, ...entry };
  return next;
}

function freshTurn(): Omit<RunState, "lastSeq" | "missingSeqs" | "activeRunId"> {
  const { lastSeq: _l, missingSeqs: _m, activeRunId: _a, ...rest } = initialRunState;
  return rest;
}

export const PREPARE = "prepare";
const FINISH = "finish";

const MAX_MISSING = 64;

const RESUME_HOLE_WINDOW = 200;

export function resumeCursor(state: Pick<RunState, "lastSeq" | "missingSeqs">): number {
  const recent = state.missingSeqs.filter((s) => state.lastSeq - s <= RESUME_HOLE_WINDOW);
  return recent.length > 0 ? Math.min(...recent) - 1 : state.lastSeq;
}

export function applyEvent(state: RunState, event: AnyTraceEvent): RunState {
  const seq = event.thread_seq;
  let missingSeqs = state.missingSeqs;
  if (seq > state.lastSeq) {
    if (state.lastSeq > 0 && seq > state.lastSeq + 1) {
      const from = Math.max(state.lastSeq + 1, seq - MAX_MISSING);
      const skipped = Array.from({ length: seq - from }, (_, i) => from + i);
      missingSeqs = [...missingSeqs, ...skipped].slice(-MAX_MISSING);
    }
  } else if (missingSeqs.includes(seq)) {
    missingSeqs = missingSeqs.filter((s) => s !== seq);
  } else {
    return state;
  }

  const base = { ...state, lastSeq: Math.max(state.lastSeq, seq), missingSeqs };
  return event.depth > 0 ? applySubEvent(base, event) : applyRunEvent(base, event);
}

function applyRunEvent(base: RunState, event: AnyTraceEvent): RunState {
  const d = event.data as Record<string, unknown>;

  switch (event.type) {
    case EventType.RunStarted:
      if (event.run_id === base.activeRunId) {
        return {
          ...base,
          status: "running",
          meta: d as unknown as RunStartedData,
          pendingApprovals: stillUndecided(base.pendingApprovals, event.run_id, (d as unknown as RunStartedData).undecided),
          blockOffset: base.blocks.length,
          thinkingOffset: base.thinking.length,
          waitingSinceMs: tsOf(event),
          stages: [preparing(event)],
        };
      }
      return {
        ...freshTurn(),
        lastSeq: base.lastSeq,
        missingSeqs: base.missingSeqs,
        activeRunId: event.run_id,
        status: "running",
        meta: d as unknown as RunStartedData,
        waitingSinceMs: tsOf(event),
        stages: [preparing(event)],
      };

    case EventType.ThinkingDelta: {
      const td = d as unknown as MessageDeltaData;
      const text = td.text ?? "";
      if (!text) return base;
      const at = base.thinkingOffset + (td.block ?? 0);
      const now = tsOf(event);
      const thinking = base.thinking.map((b, i) =>
        b.active && i !== at ? { ...b, active: false, durationMs: Math.max(0, now - b.startedAtMs) } : b,
      );
      while (thinking.length < at) thinking.push({ text: "", startedAtMs: now, active: false });
      if (thinking.length === at) thinking.push({ text: "", startedAtMs: now, active: true });
      const cur = thinking[at]!;
      thinking[at] = { ...cur, text: cur.text + text };
      return {
        ...base,
        thinking,
        waitingSinceMs: undefined,
        retrying: undefined,
        timeline: appendOnce(base.timeline, { kind: "thinking", block: at }),
      };
    }

    case EventType.ThinkingCompleted: {
      const tc = d as unknown as ThinkingCompletedData;
      const at = base.thinkingOffset + (tc.block ?? 0);
      const now = tsOf(event);
      const thinking = [...base.thinking];
      while (thinking.length <= at) {
        thinking.push({ text: "", startedAtMs: now - (tc.duration_ms ?? 0), active: false });
      }
      const cur = thinking[at]!;
      thinking[at] = {
        ...cur,
        active: false,
        durationMs: tc.duration_ms ?? Math.max(0, now - cur.startedAtMs),
        redacted: Boolean(tc.redacted) && !cur.text,
      };
      return {
        ...base,
        thinking,
        waitingSinceMs: undefined,
        retrying: undefined,
        timeline: appendOnce(base.timeline, { kind: "thinking", block: at }),
      };
    }

    case EventType.MessageDelta: {
      const md = d as unknown as MessageDeltaData;
      const delta = md.text ?? "";
      const at = base.blockOffset + (md.block ?? 0);
      const blocks = [...base.blocks];
      while (blocks.length <= at) blocks.push("");
      blocks[at] += delta;
      return {
        ...(delta ? settled(base, event) : base),
        text: base.text + delta,
        blocks,
        timeline: delta ? appendOnce(base.timeline, { kind: "text", block: at }) : base.timeline,
      };
    }

    case EventType.MessageCompleted: {
      const content = (d as unknown as MessageCompletedData).content ?? [];
      const parts = content
        .filter((b) => b.type === "text" && typeof b.text === "string")
        .map((b) => b.text as string);
      if (parts.length === 0) return { ...base, content };
      const blocks = [...base.blocks.slice(0, base.blockOffset), ...parts];
      let timeline = base.timeline;
      blocks.forEach((b, i) => {
        if (i >= base.blockOffset && b) timeline = appendOnce(timeline, { kind: "text", block: i });
      });
      return { ...base, content, text: blocks.join(""), blocks, timeline };
    }

    case EventType.MessageRetracted:
      return retracted(base, d as unknown as MessageRetractedData, event);

    case EventType.InputTaken:
      return withInputs(base, (d as unknown as InputTakenData).inputs ?? [], event);

    case EventType.TodosUpdated:
      return {
        ...base,
        todos: (d as unknown as TodosUpdatedData).todos ?? [],
        timeline: appendOnce(base.timeline, { kind: "todos" }),
      };

    case EventType.ToolStarted: {
      const t = d as unknown as ToolStartedData;
      return {
        ...settled(base, event),
        toolCalls: upsertTool(base.toolCalls, t.call_id, {
          callId: t.call_id,
          name: t.name,
          argsPreview: t.args_preview,
          args: t.args,
          status: "running",
          depth: event.depth,
          mcp: t.source === "mcp" && t.server && t.tool ? { server: t.server, tool: t.tool } : undefined,
        }),
        timeline: appendOnce(base.timeline, { kind: "tool", callId: t.call_id }),
      };
    }

    case EventType.ToolUpdated: {
      const t = d as unknown as ToolUpdatedData;
      return {
        ...base,
        toolCalls: upsertTool(base.toolCalls, t.call_id, {
          name: t.name,
          argsPreview: t.args_preview,
          args: t.args,
        }),
      };
    }

    case EventType.ToolCompleted: {
      const t = d as unknown as ToolCompletedData;
      return awaitModel(
        {
          ...base,
          pendingApprovals: withoutCall(base.pendingApprovals, event),
          toolCalls: upsertTool(base.toolCalls, t.call_id, {
            status: "ok",
            outcome: t.outcome,
            durationMs: t.duration_ms,
            resultPreview: t.result_preview,
            result: t.result,
            artifact: t.artifact,
          }),
        },
        event,
      );
    }

    case EventType.ToolFailed: {
      const t = d as unknown as ToolFailedData;
      return awaitModel(
        {
          ...base,
          pendingApprovals: withoutCall(base.pendingApprovals, event),
          toolCalls: upsertTool(base.toolCalls, t.call_id, {
            status: "error",
            outcome: t.outcome,
            durationMs: t.duration_ms,
            error: t.error,
            resultPreview: t.result_preview,
            errorKind: t.error_kind,
            deniedReason: t.denied_reason,
            fallbackApplied: t.fallback_applied,
          }),
        },
        event,
      );
    }

    case EventType.AgentMode:
      return withMode(base, event.run_id, d as unknown as AgentModeData);

    case EventType.SubagentStarted: {
      const s = d as unknown as SubagentStartedData;
      return {
        ...settled(base, event),
        subagents: upsertSubagent(base.subagents, s.subagent_run_id, {
          runId: s.subagent_run_id,
          name: s.name || t("subAgent.defaultName"),
          title: s.title || undefined,
          task: s.task ?? "",
          status: "running",
        }),
        timeline: appendOnce(base.timeline, { kind: "subagent", runId: s.subagent_run_id }),
      };
    }

    case EventType.SubagentFinished: {
      const runId = String(d.subagent_run_id ?? "");
      const failed = Boolean(d.failed) || d.status === "error";
      const stillWaiting = Boolean(d.suspended);
      const next = {
        ...base,
        pendingApprovals: withoutCall(base.pendingApprovals, event),
        subagents: upsertSubagent(base.subagents, runId, {
          status: stillWaiting ? "running" : failed ? "error" : "ok",
          outcome: d.outcome as CallOutcome | undefined,
          result: typeof d.result === "string" && d.result ? d.result : undefined,
          durationMs: typeof d.duration_ms === "number" ? d.duration_ms : undefined,
        }),
      };
      return stillWaiting ? next : awaitModel(next, event);
    }

    case EventType.FileWritten: {
      const f = d as unknown as FileWrittenData;
      return {
        ...base,
        files: upsertFile(base.files, {
          path: f.path,
          sizeBytes: f.size_bytes,
          digest: f.digest,
          deleted: false,
        }),
      };
    }

    case EventType.FileDeleted:
      return {
        ...base,
        files: upsertFile(base.files, { path: String(d.path ?? ""), deleted: true }),
      };

    case EventType.UsageUpdated: {
      const u = d as unknown as UsageUpdatedData;
      return {
        ...base,
        usage: {
          inputTokens: u.input_tokens,
          outputTokens: u.output_tokens,
          cacheRead: u.cache_read,
          cacheWrite: u.cache_write,
          totalTokens: u.total_tokens,
          thinkingOccurred: u.thinking_occurred,
        },
      };
    }

    case EventType.StageStarted: {
      const s = d as unknown as StageStartedData;
      const others = base.stages.filter((one) => one.name !== s.stage);
      return { ...base, stages: [...others, { name: s.stage, total: s.total, sinceMs: tsOf(event) }] };
    }

    case EventType.StageCompleted: {
      const s = d as unknown as StageCompletedData;
      const at = base.stages.map((one) => one.name).lastIndexOf(s.stage);
      const next: RunState = {
        ...base,
        stages: base.stages.filter((_, i) => i !== at),
        waitingSinceMs: base.waitingSinceMs === undefined ? undefined : tsOf(event),
      };
      if (s.stage === FINISH) return awaitModel(next, event);
      return s.skills?.length || s.mcp?.length ? withNotice(next, event) : next;
    }

    case EventType.SkillLoaded:
      return alreadyShown(base, d as unknown as SkillLoadedData) ? base : withNotice(base, event);

    case EventType.SkillSkipped:
    case EventType.McpToolDrift:
    case EventType.McpToolSkipped:
    case EventType.KnowledgeSkipped:
    case EventType.MemorySkipped:
      return withNotice(base, event);

    case EventType.ContextCompacted: {
      const c = d as unknown as ContextCompactedData;
      const seq = event.thread_seq || event.seq;
      return {
        ...base,
        compactions: [
          ...base.compactions,
          {
            seq,
            variant: "compacted",
            messagesSummarized: c.messages_summarized,
            tokensBefore: c.tokens_before,
            tokensAfter: c.tokens_after,
            summary: c.summary,
            degraded: Boolean(c.degraded),
            reason: c.reason,
            restoredFiles: c.restored_files ?? [],
          },
        ],
        timeline: appendOnce(base.timeline, { kind: "compaction", seq }),
      };
    }

    case EventType.ContextCleared: {
      const c = d as unknown as ContextClearedData;
      const seq = event.thread_seq || event.seq;
      return {
        ...base,
        compactions: [
          ...base.compactions,
          {
            seq,
            variant: "cleared",
            messagesSummarized: 0,
            tokensBefore: 0,
            tokensAfter: 0,
            summary: "",
            degraded: false,
            reason: c.reason,
            cleared: c.cleared,
            tokensFreed: c.tokens_freed,
          },
        ],
        timeline: appendOnce(base.timeline, { kind: "compaction", seq }),
      };
    }

    case EventType.ContextUsage: {
      if (event.depth > 0) return base;
      return { ...base, contextUsage: d as unknown as ContextUsageData };
    }

    case EventType.ApprovalRequired: {
      const a = d as unknown as ApprovalRequiredData;
      return withApproval(settled(base, event), {
        ...approvalOf(a),
        runId: a.run_id ?? event.run_id,
      });
    }

    case EventType.QuestionAnswered:
      return withAnswer(base, d as unknown as QuestionAnsweredData);

    case EventType.TakeoverSettled:
      return withTakeover(base, d as unknown as TakeoverSettledData);

    case EventType.TitleGenerated:
      return { ...base, generatedTitle: String(d.title ?? "") };

    case EventType.RunFinished:
      return {
        ...ended(base, event),
        status: "succeeded",
        unmet: (d as unknown as RunFinishedData).unmet,
        pendingApprovals: withoutApprovalsOf(base.pendingApprovals, event.run_id),
        subagents: settleSubagents(base.subagents, "ok"),
      };

    case EventType.RunFailed: {
      const f = d as unknown as RunFailedData;
      return {
        ...ended(base, event),
        status: "failed",
        pendingApprovals: withoutApprovalsOf(base.pendingApprovals, event.run_id),
        subagents: settleSubagents(base.subagents, "error"),
        error: {
          kind: f.error_kind ?? "unknown",
          message: f.message ?? t("run.failed"),
          partialText: f.partial_text,
        },
      };
    }

    case EventType.RunCancelled:
      return {
        ...ended(base, event),
        status: "cancelled",
        pendingApprovals: withoutApprovalsOf(base.pendingApprovals, event.run_id),
        subagents: settleSubagents(base.subagents, "error"),
      };

    case EventType.RunSuspended: {
      const waits = (d as unknown as RunSuspendedData).waiting_on ?? [];
      const subRunOf = { ...base.subRunOf };
      for (const w of waits) {
        if (w.reason === "subagent" && w.tool_call_id) subRunOf[w.tool_call_id] = w.token;
      }
      return { ...ended(base, event), status: "suspended", subRunOf };
    }

    case EventType.RunResumed: {
      if (event.run_id !== base.activeRunId) return base;
      const resumed = d as unknown as RunResumedData;
      const next = withoutCalls(withoutLastThinking(base, resumed.discard_thinking ?? 0), resumed.discard_calls ?? []);
      let discard = resumed.discard_chars ?? 0;
      if (discard <= 0) return next;
      const blocks = [...next.blocks];
      for (let i = blocks.length - 1; i >= next.blockOffset && discard > 0; i--) {
        const keep = Math.max(blocks[i]!.length - discard, 0);
        discard -= blocks[i]!.length - keep;
        blocks[i] = blocks[i]!.slice(0, keep);
      }
      return { ...next, blocks, text: blocks.join("") };
    }

    default:
      return base;
  }
}

export function applyEvents(state: RunState, events: AnyTraceEvent[]): RunState {
  return events.reduce(applyEvent, state);
}

export function isStreamDone(status: StreamStatus): boolean {
  return status === "succeeded" || status === "failed" || status === "cancelled";
}

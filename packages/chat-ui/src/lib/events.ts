import type { AnyRule, EventType as BackendEvent, ThreadContextOut, ThreadOut } from "@atlas/api-types/agent";

export const EventType = {
  RunStarted: "run.started",
  RunFinished: "run.finished",
  RunFailed: "run.failed",
  RunCancelled: "run.cancelled",
  RunSuspended: "run.suspended",
  RunResumed: "run.resumed",
  ThinkingDelta: "thinking.delta",
  ThinkingCompleted: "thinking.completed",
  MessageDelta: "message.delta",
  MessageCompleted: "message.completed",
  MessageRetracted: "message.retracted",
  InputTaken: "input.taken",
  TodosUpdated: "todos.updated",
  ToolStarted: "tool.started",
  ToolUpdated: "tool.updated",
  ToolCompleted: "tool.completed",
  ToolFailed: "tool.failed",
  SubagentStarted: "subagent.started",
  SubagentStep: "subagent.step",
  SubagentFinished: "subagent.finished",
  FileWritten: "file.written",
  FileDeleted: "file.deleted",
  UsageUpdated: "usage.updated",
  ApprovalRequired: "approval.required",
  QuestionAnswered: "question.answered",
  TakeoverSettled: "takeover.settled",
  AgentMode: "agent.mode",
  ContextCompacted: "context.compacted",
  ContextCleared: "context.cleared",
  ContextUsage: "context.usage",
  TitleGenerated: "thread.title_generated",
  StageStarted: "stage.started",
  StageCompleted: "stage.completed",
  SkillLoaded: "skill.loaded",
  SkillSkipped: "skill.skipped",
  McpToolDrift: "mcp.tool_drift",
  McpToolSkipped: "mcp.tool_skipped",
  KnowledgeSkipped: "knowledge.skipped",
  MemorySkipped: "memory.skipped",
} as const satisfies Record<string, BackendEvent>;

export type EventTypeValue = (typeof EventType)[keyof typeof EventType];

export const TERMINAL_EVENTS: readonly string[] = [
  EventType.RunFinished,
  EventType.RunFailed,
  EventType.RunCancelled,
];

export type TodoStatus = "pending" | "in_progress" | "completed";

export interface Todo {
  id?: string | number;
  content: string;
  status: TodoStatus;
}

export interface RunStartedData {
  agent_slug: string;
  agent_name: string;
  model: string;
  params?: Record<string, string | number | boolean>;
  effort: string | null;
  thinking: string;
  tools: string[];
  unsupported_tools?: string[];
  undecided?: string[];
}

export interface RunFinishedData {
  total_tokens: number;
  text_len: number;
  unmet?: string;
}

export interface RunFailedData {
  error_kind: string;
  message: string;
  partial_text?: string;
  [k: string]: unknown;
}

export interface RunCancelledData {
  partial_text_len: number;
}

export interface SuspensionWait {
  tool_call_id: string;
  reason: "subagent" | "approval" | "replay";
  token: string;
}

export interface RunResumedData {
  reason: "handoff" | "expired";
  discard_chars: number;
  discard_thinking?: number;
  discard_calls?: string[];
  takeovers: number;
}

export interface RunSuspendedData {
  waiting_on: SuspensionWait[];
  partial_text_len: number;
}

export interface MessageDeltaData {
  text: string;
  block?: number;
}

export interface ThinkingCompletedData {
  block: number;
  duration_ms?: number;
  redacted?: boolean;
}

export interface ContentBlock {
  type: string;
  text?: string;
  [k: string]: unknown;
}

export interface MessageCompletedData {
  content: ContentBlock[];
}

export interface MessageRetractedData {
  block: number;
  thinking_from: number;
  reason: string;
  attempt?: number;
}
export interface TakenInput {
  id: string;
  content: ContentBlock[];
}
export interface InputTakenData {
  inputs: TakenInput[];
}
export interface TodosUpdatedData {
  todos: Todo[];
}

export interface ToolStartedData {
  call_id: string;
  name: string;
  args_preview?: string;
  args?: unknown;
  source?: "mcp";
  server?: string;
  tool?: string;
}

export interface ToolUpdatedData {
  call_id: string;
  name?: string;
  args_preview?: string;
  args?: unknown;
}

export type CallOutcome = "done" | "failed" | "not_run" | "unknown";
export interface ToolCompletedData {
  call_id: string;
  outcome?: CallOutcome;
  duration_ms?: number;
  result_preview?: string;
  result?: unknown;
  status?: string;
  artifact?: ToolArtifact;
}

export interface MemoryArtifact {
  action: "saved" | "forgotten";
  scope: string;
  topic?: string;
  number?: number;
  content?: string;
  removed: number[];
  revision?: string | null;
}

export interface ChartSnapshot {
  id: string;
  kind: string;
  title: string;
  config: Record<string, unknown> & { data?: Record<string, unknown>[] };
  columns: { name: string; type: "number" | "text" }[];
  rows: number;
  bytes: number;
  catalog_version: string;
  origin: { kind: "inline" } | { kind: "file"; path: string };
}

export interface TaskNotice {
  title: string;
  body: string;
  key: string;
  state: "kept" | "told" | "trial" | "full" | "closed";
}

export interface TaskDraft {
  id: string;
  agent_id: string;
  device_id: string | null;
  name: string;
  instructions: string;
  time: AnyRule;
  timezone: string;
  every_run: boolean;
  assumed: string[];
  next: string[];
}

export interface ToolArtifact {
  memory?: MemoryArtifact;
  chart?: ChartSnapshot;
  notice?: TaskNotice;
  task_draft?: TaskDraft;
}

export interface ToolFailedData {
  call_id: string;
  outcome?: CallOutcome;
  duration_ms?: number;
  error?: string;
  error_kind?: string;
  fallback_applied?: boolean;
  denied_reason?: string;
  result?: unknown;
  result_preview?: string;
}

export type PermissionMode = "manual" | "accept_edits" | "auto" | "plan" | (string & {});

export interface AgentModeData {
  requested: PermissionMode | null;
  effective: PermissionMode | null;
  degraded: boolean;
  source?: string;
}

export type ApprovalMode = NonNullable<ThreadOut["approval_mode"]>;

export interface FileWrittenData {
  path: string;
  size_bytes?: number;
  digest?: string;
}

export interface FileDeletedData {
  path: string;
}

export interface UsageUpdatedData {
  input_tokens?: number;
  output_tokens?: number;
  cache_read?: number;
  cache_write?: number;
  total_tokens?: number;
  thinking_occurred?: boolean;
}

export interface SubagentStartedData {
  subagent_run_id: string;
  name: string;
  title?: string;
  task: string;
}

export interface SubagentStepData {
  subagent_run_id: string;
  index: number;
  summary: string;
}

export interface SubagentFinishedData {
  subagent_run_id: string;
  failed: boolean;
  outcome?: CallOutcome;
  call_id?: string;
  name?: string;
  status?: string;
  result?: string;
  result_preview?: string;
  suspended?: boolean;
  duration_ms?: number;
}

export interface ContextCompactedData {
  messages_summarized: number;
  tokens_before: number;
  tokens_after: number;
  summary: string;
  degraded?: boolean;
  reason?: string;
  restored_files?: string[];
}

export interface ContextClearedData {
  cleared: number;
  tokens_freed: number;
  reason?: string;
}

export type ContextUsageData = NonNullable<ThreadContextOut["usage"]>;

export interface TitleGeneratedData {
  title: string;
  degraded?: boolean;
}

export interface ApprovalRequiredData {
  approval_id: string;
  tool_name: string;
  args: unknown;
  reason: string;
  approval_kind?: "tool" | "plan" | "question" | "takeover";
  tool_call_id?: string;
  source?: string;
  execution_modes?: ApprovalMode[];
  accepts_feedback?: boolean;
  ordered?: boolean;
  run_id?: string;
}

export interface QuestionOption {
  label: string;
  description: string;
  recommended?: boolean;
}

export interface QuestionSpec {
  question: string;
  header: string;
  options: QuestionOption[];
  multi_select?: boolean;
}

export interface AskUserQuestionArgs {
  questions: QuestionSpec[];
}

export type AnswerSource = "user" | "recommended" | "skipped";

export interface QuestionAnswerData {
  header: string;
  question: string;
  selected: string[];
  other: string | null;
  by: AnswerSource;
}

export interface QuestionAnsweredData {
  approval_id: string;
  tool_call_id: string;
  answers: QuestionAnswerData[];
  feedback?: string | null;
}

export interface TakeoverArgs {
  reason: string;
  url: string;
}

export interface TakeoverLoginData {
  saved: boolean;
  sites: string[];
}

export interface TakeoverSettledData {
  approval_id: string;
  tool_call_id: string;
  decision: "approved" | "rejected" | "expired" | "failed";
  note?: string;
  login?: TakeoverLoginData;
}

interface Envelope<T extends string, D> {
  seq: number;
  thread_seq: number;
  run_id: string;
  ts: string;
  depth: number;
  type: T;
  data: D;
}

export type StageName = "prepare" | "select" | "sandbox" | "finish" | (string & {});

export interface StageStartedData {
  stage: StageName;
  total?: number;
}

export interface StageCompletedData {
  stage: StageName;
  duration_ms: number;
  via?: "model" | "keyword" | "name";
  skills?: { slug: string; title: string; version: number; tools: number }[];
  mcp?: { server: string; title: string; tools: number }[];
  missing?: string[];
}

export interface SkillLoadedData {
  slug: string;
  version: number;
  call_id?: string;
}

export interface SkillSkippedData {
  slug: string;
  version: number;
  reason: string;
}

export interface McpToolDriftData {
  tool: string;
  server: string;
  old_digest?: string | null;
  new_digest?: string;
  action: "used" | "blocked" | "pending_review" | "rejected";
}

export interface McpToolSkippedData {
  server: string;
  tools: string[];
  reason: "forbidden" | "no_key" | "unavailable";
  subject: string;
  message: string;
}

export interface KnowledgeSkippedData {
  set_ids?: string[];
  dataset_ids?: string[];
  subject: string | null;
  message: string;
}

export interface MemorySkippedData {
  message: string;
}
export type TraceEvent =
  | Envelope<typeof EventType.RunStarted, RunStartedData>
  | Envelope<typeof EventType.RunFinished, RunFinishedData>
  | Envelope<typeof EventType.RunFailed, RunFailedData>
  | Envelope<typeof EventType.RunCancelled, RunCancelledData>
  | Envelope<typeof EventType.RunSuspended, RunSuspendedData>
  | Envelope<typeof EventType.RunResumed, RunResumedData>
  | Envelope<typeof EventType.ThinkingDelta, MessageDeltaData>
  | Envelope<typeof EventType.ThinkingCompleted, ThinkingCompletedData>
  | Envelope<typeof EventType.MessageDelta, MessageDeltaData>
  | Envelope<typeof EventType.MessageCompleted, MessageCompletedData>
  | Envelope<typeof EventType.MessageRetracted, MessageRetractedData>
  | Envelope<typeof EventType.InputTaken, InputTakenData>
  | Envelope<typeof EventType.TodosUpdated, TodosUpdatedData>
  | Envelope<typeof EventType.ToolStarted, ToolStartedData>
  | Envelope<typeof EventType.ToolUpdated, ToolUpdatedData>
  | Envelope<typeof EventType.ToolCompleted, ToolCompletedData>
  | Envelope<typeof EventType.ToolFailed, ToolFailedData>
  | Envelope<typeof EventType.SubagentStarted, SubagentStartedData>
  | Envelope<typeof EventType.SubagentStep, SubagentStepData>
  | Envelope<typeof EventType.SubagentFinished, SubagentFinishedData>
  | Envelope<typeof EventType.FileWritten, FileWrittenData>
  | Envelope<typeof EventType.FileDeleted, FileDeletedData>
  | Envelope<typeof EventType.UsageUpdated, UsageUpdatedData>
  | Envelope<typeof EventType.ApprovalRequired, ApprovalRequiredData>
  | Envelope<typeof EventType.QuestionAnswered, QuestionAnsweredData>
  | Envelope<typeof EventType.TakeoverSettled, TakeoverSettledData>
  | Envelope<typeof EventType.AgentMode, AgentModeData>
  | Envelope<typeof EventType.ContextCompacted, ContextCompactedData>
  | Envelope<typeof EventType.ContextCleared, ContextClearedData>
  | Envelope<typeof EventType.ContextUsage, ContextUsageData>
  | Envelope<typeof EventType.TitleGenerated, TitleGeneratedData>
  | Envelope<typeof EventType.StageStarted, StageStartedData>
  | Envelope<typeof EventType.StageCompleted, StageCompletedData>
  | Envelope<typeof EventType.SkillLoaded, SkillLoadedData>
  | Envelope<typeof EventType.SkillSkipped, SkillSkippedData>
  | Envelope<typeof EventType.McpToolDrift, McpToolDriftData>
  | Envelope<typeof EventType.McpToolSkipped, McpToolSkippedData>
  | Envelope<typeof EventType.KnowledgeSkipped, KnowledgeSkippedData>
  | Envelope<typeof EventType.MemorySkipped, MemorySkippedData>;

export type UnknownTraceEvent = Envelope<string, Record<string, unknown>>;

export type AnyTraceEvent = TraceEvent | UnknownTraceEvent;

export function parseTraceEvent(raw: string): AnyTraceEvent | null {
  try {
    const v = JSON.parse(raw) as Partial<UnknownTraceEvent>;
    if (typeof v.seq !== "number" || typeof v.type !== "string") return null;
    return {
      seq: v.seq,
      thread_seq: typeof v.thread_seq === "number" ? v.thread_seq : 0,
      run_id: String(v.run_id ?? ""),
      ts: String(v.ts ?? ""),
      depth: typeof v.depth === "number" ? v.depth : 0,
      type: v.type,
      data: (v.data ?? {}) as Record<string, unknown>,
    } as AnyTraceEvent;
  } catch {
    return null;
  }
}

export function isTerminalEvent(type: string): boolean {
  return TERMINAL_EVENTS.includes(type);
}

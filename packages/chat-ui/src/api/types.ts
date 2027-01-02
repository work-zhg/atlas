import type { AgentOut, RunOut } from "@atlas/api-types/agent";

export type {
  AgentCreate,
  AgentDetailOut as AgentDetail,
  AgentIdentityOut as AgentIdentity,
  AgentOut as Agent,
  AgentSpecIn,
  AgentUpdate,
  AgentVersionDetailOut as AgentVersionDetail,
  AgentVersionOut as AgentVersion,
  ApprovalDecision,
  CompactionSpecIn,
  LimitSpecIn,
  MessageOut as Message,
  ModelInfo,
  ModelSpecIn,
  PendingApprovalList,
  PendingInputOut as PendingInput,
  PreviewSessionOut,
  RunAccepted,
  RunOut as Run,
  SettledApproval,
  SettledApprovalList,
  ThreadCreate,
  ThreadOut as Thread,
  ToolInfo,
  WorkspaceFile,
  WorkspaceFilesOut,
} from "@atlas/api-types/agent";

export type AgentStatus = AgentOut["status"];
export type AuthSubject = AgentOut["auth_subject"];
export type RunStatus = RunOut["status"];

export interface Page<T> {
  data: T[];
  next_cursor?: string | null;
}

export const TERMINAL_RUN_STATUSES = [
  "succeeded",
  "failed",
  "cancelled",
  "interrupted",
] as const satisfies readonly RunStatus[];

export function isTerminal(status: RunStatus): boolean {
  return (TERMINAL_RUN_STATUSES as readonly string[]).includes(status);
}

export type {
  McpServerDetailOut as McpServerDetail,
  McpServerListOut,
  McpServerSummary,
  McpToolOut as McpTool,
  SkillListItem,
  SkillListOut,
  SkillReference,
  SkillRefIn,
  SkillUsageOut,
} from "@atlas/api-types/agent";

export type {
  BackfillOut as MemoryBackfill,
  EntryDetailOut as MemoryEntryDetail,
  EntryListOut as MemoryEntryList,
  EntryOut as MemoryEntry,
  MemorySettingsOut as MemorySettings,
  RevisionListOut as MemoryRevisionList,
  RevisionOut as MemoryRevision,
  TopicDetailOut as MemoryTopicDetail,
  TopicOut as MemoryTopic,
  WriteOut as MemoryWrite,
} from "@atlas/api-types/agent";

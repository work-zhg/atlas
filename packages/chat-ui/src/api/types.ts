/**
 * 页面上用的名字 —— 形状全部由后端生成（@atlas/api-types/agent），这里不写字段。
 * 后端改了接口：uv run python scripts/api_types.py write agent，对不上的地方编译时就报错。
 */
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
  PreviewSessionOut,
  RunAccepted,
  RunOut as Run,
  ThreadCreate,
  ThreadOut as Thread,
  ToolInfo,
  WorkspaceFile,
  WorkspaceFilesOut,
} from "@atlas/api-types/agent";

export type AgentStatus = AgentOut["status"];
/** 以谁的权限运行：user = 发起的人，agent = 智能体自己 */
export type AuthSubject = AgentOut["auth_subject"];
export type RunStatus = RunOut["status"];

/** 游标分页的一页 */
export interface Page<T> {
  data: T[];
  next_cursor?: string | null;
}

/** run 是否已进入终态 —— SSE 要不要继续连、能不能取消，都看它 */
export const TERMINAL_RUN_STATUSES = [
  "succeeded",
  "failed",
  "cancelled",
  "interrupted",
] as const satisfies readonly RunStatus[];

export function isTerminal(status: RunStatus): boolean {
  return (TERMINAL_RUN_STATUSES as readonly string[]).includes(status);
}

// ---------- 技能 / MCP（运行时侧的只读视图）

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

// ---------- 记忆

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

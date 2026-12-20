/**
 * TraceEvent 契约的前端镜像 —— 对齐 docs/backend-design.md §4.2。
 *
 * ★ 这份类型**生成不了**：TraceEvent.data 在 OpenAPI 里是自由 dict，
 *   openapi-typescript 只能给出 Record<string, unknown>。而 data 恰恰是
 *   前端渲染的全部依据，所以手写判别联合，让 tsc 帮忙兜住字段名拼错。
 *
 * 契约三条规则（破了就是 breaking change）：
 *   1. todos.updated 是**全量快照**，前端不做 diff 合并
 *   2. seq 在单个 run 内从 1 严格递增无空洞，靠它去重与补齐
 *   3. data 只增字段不删不改类型 —— 所以未知 type 必须静默忽略，不能抛错
 */

export const EventType = {
  RunStarted: "run.started",
  RunFinished: "run.finished",
  RunFailed: "run.failed",
  RunCancelled: "run.cancelled",
  /**
   * 这一段跑完了，但这一轮**没结束** —— 在等子智能体的结果（可能等一小时）。
   *
   * ★ 不是终态事件：SSE 不关闭，后面还会来这一轮真正的结束。放进
   *   TERMINAL_EVENTS 的话流会在委派刚开始时断掉，用户永远等不到结论。
   */
  RunSuspended: "run.suspended",
  /**
   * 这一轮换了一个服务实例继续跑（停机交接 / 实例崩溃后被接管）。紧随其后是新一段的
   * run.started。data.discard_chars 是上一个实例已流出、但会重做的那段正文 —— 丢掉它，
   * 否则同一段话出现两遍。
   */
  RunResumed: "run.resumed",
  ThinkingDelta: "thinking.delta",
  ThinkingCompleted: "thinking.completed",
  MessageDelta: "message.delta",
  MessageCompleted: "message.completed",
  TodosUpdated: "todos.updated",
  ToolStarted: "tool.started",
  /** 工具调用的参数 / 名字补全（acp 先发只有标题的调用，参数随后补上）。按 call_id 合并，不是新调用 */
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
  /** 用户回答了 ask_user_question（doc/ask-user-question-design.html）。问题卡片据此显示答案 */
  QuestionAnswered: "question.answered",
  /** 请人接管浏览器有了结果（c4-model/agent/browser/design-browser.html）。接管卡片据此显示结果 */
  TakeoverSettled: "takeover.settled",
  /** acp：这一轮 CLI 实际生效的权限模式（可能被降级，必须让用户看见） */
  AgentMode: "agent.mode",
  ContextCompacted: "context.compacted",
  /** 旧的工具结果被清除以节省上下文（上下文管理 §8 ②） */
  ContextCleared: "context.cleared",
  /** 每次模型调用的上下文用量与构成（上下文管理 §16） */
  ContextUsage: "context.usage",
  TitleGenerated: "thread.title_generated",
  /** 模型读了某个技能的 SKILL.md —— 「选中了这个技能」唯一可观测的信号 */
  SkillLoaded: "skill.loaded",
  /** 引用的技能这一轮没装上（紧急下架等）。必须让用户看见 */
  SkillSkipped: "skill.skipped",
  /** MCP 工具定义与保存时不一致，或尚未复核 */
  McpToolDrift: "mcp.tool_drift",
  /** 经 MCP 网关时，这一轮的权限主体用不了某个服务（没权限 / 没 Key / 网关不可用），本轮跳过 */
  McpToolSkipped: "mcp.tool_skipped",
  /** 这一轮的权限主体读不到某些已绑定的知识库，本轮跳过（auto 模式检索时） */
  KnowledgeSkipped: "knowledge.skipped",
} as const;

export type EventTypeValue = (typeof EventType)[keyof typeof EventType];

/** run 终态事件 —— 收到即关闭 SSE，不再重连。 */
export const TERMINAL_EVENTS: readonly string[] = [
  EventType.RunFinished,
  EventType.RunFailed,
  EventType.RunCancelled,
];

// ---------- data 载荷 ----------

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
  /** 智能体配置的模型参数（key-value）；没设的由模型平台按登记补 */
  params?: Record<string, string | number | boolean>;
  effort: string | null;
  /** 配置里的思考：没设是 auto；off 时等待提示不说「正在思考」 */
  thinking: string;
  tools: string[];
  /** 请求了但本期未接的工具。§13.2 不允许静默降级，必须显示出来。 */
  unsupported_tools?: string[];
}

export interface RunFinishedData {
  total_tokens: number;
  text_len: number;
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
  /** 被拦下的那次调用。reason = subagent 时就是 subagent.started 的 subagent_run_id */
  tool_call_id: string;
  /** 等 SubAgent 的结论，还是等人点头；replay 是接管时要用同一个调用重放的（不等任何东西）。 */
  reason: "subagent" | "approval" | "replay";
  /** subagent → 子 run 的 id；approval → approval 的 id；replay → tool_call_id。 */
  token: string;
}

export interface RunResumedData {
  reason: "handoff" | "expired";
  discard_chars: number;
  /** 上一个实例最后一次模型调用的思考块数：那次调用要重做，这几块思考要丢掉（旧后端没有） */
  discard_thinking?: number;
  takeovers: number;
}

export interface RunSuspendedData {
  /**
   * 这一轮在等什么。
   *
   * ★ 带 reason 是必须的：UI 要区分「在等机器」和「在等你」—— 前者用户只能
   *   干等，后者需要他行动（去点那个弹窗）。
   */
  waiting_on: SuspensionWait[];
  partial_text_len: number;
}

export interface MessageDeltaData {
  text: string;
  /**
   * 段号。模型调工具前说的话与拿到结果后的结论是**两轮发言**，后端按工具
   * 调用切段（server 的 domain/events.py::Answer）。没有它的话流式过程中
   * 只能把两轮糊成一条 —— 用户分不出哪句是结论。
   *
   * thinking.delta 复用同一个 data 形状：block 是这一段里第几次思考（每次模型调用一块）。
   * 旧后端不带，按 0。
   */
  block?: number;
}

/** 一块思考结束：用时由后端停表（思考完紧跟着写很长的工具参数时，前端倒推会算多） */
export interface ThinkingCompletedData {
  block: number;
  duration_ms?: number;
  /** 思考过、但没有可见的思考正文（加密 / 省略）：只显示用时，不能展开 */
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

export interface TodosUpdatedData {
  todos: Todo[];
}

export interface ToolStartedData {
  call_id: string;
  name: string;
  args_preview?: string;
  args?: unknown;
  /** mcp = 智能体配的 MCP 工具（server、tool 是服务名和工具名）；平台工具、CLI 的工具没有 */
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

export interface ToolCompletedData {
  call_id: string;
  duration_ms?: number;
  result_preview?: string;
  result?: unknown;
  status?: string;
  /** 工具给界面的结构化结果（不给模型看），如保存记忆后的条目编号与修订 id */
  artifact?: ToolArtifact;
}

/** 记忆工具（save_memory / forget_memory）的结果（doc/memory-design.html §4.7） */
export interface MemoryArtifact {
  action: "saved" | "forgotten";
  scope: string;
  topic?: string;
  number?: number;
  content?: string;
  removed: number[];
  /** 这次写入的修订 id：撤销用 */
  revision?: string | null;
}

/**
 * 图表工具（render_chart）定格的一张图（c4-model/agent/chart/code-chart-render.html · ChartSnapshot）。
 * 后端快照的前端镜像：TraceEvent.data 生成不了类型，手写在这里。
 */
export interface ChartSnapshot {
  id: string;
  /** ant-design-charts 的组件名：Line、Column、Pie…… */
  kind: string;
  title: string;
  /** 完整的 ant-design-charts 配置（含 data）。宽高、主题、动画不在里面，由界面定 */
  config: Record<string, unknown> & { data?: Record<string, unknown>[] };
  columns: { name: string; type: "number" | "text" }[];
  rows: number;
  bytes: number;
  /** 目录版本（配置写法对应 ant-design-charts 的版本）：界面不认识就不画、切数据表 */
  catalog_version: string;
  origin: { kind: "inline" } | { kind: "file"; path: string };
}

export interface ToolArtifact {
  memory?: MemoryArtifact;
  chart?: ChartSnapshot;
}

export interface ToolFailedData {
  call_id: string;
  duration_ms?: number;
  error: string;
  /** "auto_mode_denied" = 被 CLI 的 auto 模式判定为有风险而拦下（不是工具坏了） */
  error_kind?: string;
  fallback_applied?: boolean;
  /** auto 模式的拦截类别，如 "Unverifiable Deletion Target" */
  denied_reason?: string;
  result?: unknown;
  result_preview?: string;
}

/** 平台的权限模式取值；不认识的（未来新增的）原样透传 */
export type PermissionMode = "manual" | "accept_edits" | "auto" | "plan" | (string & {});

export interface AgentModeData {
  requested: PermissionMode | null;
  /** null = CLI 不支持权限模式 */
  effective: PermissionMode | null;
  degraded: boolean;
  /** 为什么变：plan_approved = 计划获批、换成用户选的执行模式（native）。缺省 = run 开始时协商的结果（acp） */
  source?: string;
}

/** native 智能体的审批模式（doc/native-approval-mode-design.html） */
export type ApprovalMode = "plan" | "manual" | "auto";

export const APPROVAL_MODE_LABEL: Record<ApprovalMode, string> = {
  plan: "规划",
  manual: "手动",
  auto: "自动",
};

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
  /** 短标题（task 调用的 description）；旧事件没有 */
  title?: string;
  /** 任务书：SubAgent 收到的全部输入 */
  task: string;
}

export interface SubagentStepData {
  subagent_run_id: string;
  index: number;
  summary: string;
}

/** subagent.finished：委派（task 调用）有了结论。字段同 tool.completed，外加子 run 和成败 */
export interface SubagentFinishedData {
  subagent_run_id: string;
  failed: boolean;
  call_id?: string;
  name?: string;
  status?: string;
  /** 结论正文 */
  result?: string;
  result_preview?: string;
  /** 旧事件：挂起时也发过一条，带它表示子智能体还在跑、只是不再占着进程等 */
  suspended?: boolean;
  duration_ms?: number;
}

export interface ContextCompactedData {
  messages_summarized: number;
  tokens_before: number;
  tokens_after: number;
  summary: string;
  degraded?: boolean;
  /** threshold = 达到压缩档；overflow = 模型报上下文过长后的强制压缩 */
  reason?: string;
  /** 压缩后重新附上的文件（工作集恢复） */
  restored_files?: string[];
  circuit_open?: boolean;
}

export interface ContextClearedData {
  cleared: number;
  tokens_freed: number;
  /** threshold = 达到清理档；idle = 缓存已过期顺手清理 */
  reason?: string;
}

export interface ContextComposition {
  system: number;
  tools: number;
  summary: number;
  conversation: number;
  tool_results: number;
  attachments: number;
}

export interface ContextUsageData {
  tokens: number;
  /** usage = 以模型返回的用量为准；estimate = 估算；acp = CLI 上报 */
  basis: string;
  context_window: number;
  /** 窗口是兜底的估计值：模型平台里这个模型没登记上下文窗口 */
  window_assumed?: boolean;
  effective_window: number;
  input_tokens?: number;
  output_tokens?: number;
  thresholds?: { clear: number | null; compact: number; warn: number | null };
  composition?: ContextComposition;
  attachments?: string[];
  compaction_disabled?: boolean;
}

export interface TitleGeneratedData {
  title: string;
  degraded?: boolean;
}

export interface ApprovalRequiredData {
  approval_id: string;
  tool_name: string;
  args: unknown;
  reason: string;
  /**
   * tool = 工具调用的确认；plan = 规划模式提交的计划（args.plan）；
   * question = 智能体向用户提的问题（args.questions，见 AskUserQuestionArgs）；
   * takeover = 请人接管浏览器（args 见 TakeoverArgs）。缺省 = tool
   */
  approval_kind?: "tool" | "plan" | "question" | "takeover";
  /** 对应的工具调用。问题卡片据此把那一行工具调用收起来（卡片就是它的完整呈现） */
  tool_call_id?: string;
  /** 为什么问：manual_mode / auto_uncertain / judge_failed / plan_mode。acp 没有这一项 */
  source?: string;
  /** 计划获批时可选的执行模式（作者允许的范围），只在 approval_kind = plan 时有 */
  execution_modes?: ApprovalMode[];
  /** 拒绝原因 / 修改意见会交给模型。acp 的权限应答带不了原因，没有这一项 */
  accepts_feedback?: boolean;
  /**
   * 决策要提交到哪个 run。**委派场景下不等于当前流的 run** ——
   * 子智能体的审批发生在子 run 上，由父 run 的流代为转发（server 的
   * services/subagent.py::_forward_approvals），提交时必须回到子 run 的
   * 端点。缺省 = 当前流的 run（native 的普通审批就是这种）。
   */
  run_id?: string;
}

/** ask_user_question 的参数（kernel/middleware/ask_user.py）。推荐项是选项的属性，不是文字标记 */
export interface QuestionOption {
  label: string;
  description: string;
  recommended?: boolean;
}

export interface QuestionSpec {
  question: string;
  /** ≤ 12 字的短标签 */
  header: string;
  options: QuestionOption[];
  multi_select?: boolean;
}

export interface AskUserQuestionArgs {
  questions: QuestionSpec[];
}

/** 一题的答案从哪来：用户选 / 用户没逐题作答、按推荐 / 跳过（交给智能体定） */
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
  /** 与问题一一对应；用户没按选项回答（rejected）时为空，原话在 feedback */
  answers: QuestionAnswerData[];
  feedback?: string | null;
}

/** request_takeover 的参数（kernel/middleware/takeover.py）：给人看的一句话、要打开的地址 */
export interface TakeoverArgs {
  reason: string;
  url: string;
}

export interface TakeoverLoginData {
  /** 这次登录的站点存下来了没有（存失败也照样交还） */
  saved: boolean;
  sites: string[];
}

export interface TakeoverSettledData {
  approval_id: string;
  tool_call_id: string;
  /** approved = 交还；rejected = 没有处理；expired = 失效；failed = 审批系统故障 */
  decision: "approved" | "rejected" | "expired" | "failed";
  note?: string;
  login?: TakeoverLoginData;
}

// ---------- 事件信封 ----------

interface Envelope<T extends string, D> {
  /** run 内单调递增。会话流下只剩诊断价值 —— 游标是 thread_seq。 */
  seq: number;
  /**
   * 会话内单调递增 —— **会话流的游标**，去重与续传都以它为准。
   *
   * ★ 两个序号不能混用。数值相近（都是小整数），混了不报错，只是重连时
   *   游标被拿到另一个体系里比较，补发范围整个错位。
   */
  thread_seq: number;
  run_id: string;
  ts: string;
  /**
   * = run 在委派树里的深度：0 主 agent，1 子智能体。
   *
   * ★ 会话流里两者混在一条流上，靠它路由：depth≥1 的事件不能进主轮次的
   *   状态（子 run 的 run.finished 会把主轮次标成结束，它的 delta 会让
   *   子智能体的话冒进主对话）。见 run-reducer 的 applyEvent。
   */
  depth: number;
  type: T;
  data: D;
}

export interface SkillLoadedData {
  slug: string;
  version: number;
  call_id?: string;
}

export interface SkillSkippedData {
  slug: string;
  version: number;
  /** revoked = 紧急下架 */
  reason: string;
}

export interface McpToolDriftData {
  /** spec 标识 mcp:server:tool；整台 server 被拦时是 mcp:server:* */
  tool: string;
  server: string;
  old_digest?: string | null;
  new_digest?: string;
  /** used = 提示后照常用；blocked = 本轮不装；pending_review / rejected = 复核闸门 */
  action: "used" | "blocked" | "pending_review" | "rejected";
}

export interface McpToolSkippedData {
  server: string;
  /** spec 标识 mcp:server:tool；ACP 按服务下发时是 mcp:server:* */
  tools: string[];
  /** forbidden = 没被授权；no_key = 没有 API Key；unavailable = MCP 网关暂时不可用 */
  reason: "forbidden" | "no_key" | "unavailable";
  /** 权限主体（用户中心 uid） */
  subject: string;
  /** 给人看的说明（后端写好） */
  message: string;
}

export interface KnowledgeSkippedData {
  /** 被跳过的知识集 id（权限主体用不了，就不给名称） */
  set_ids?: string[];
  /** 知识集归知识库之前的旧事件：被跳过的知识库 id */
  dataset_ids?: string[];
  /** 权限主体（用户中心 uid） */
  subject: string | null;
  /** 给人看的说明（后端写好） */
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
  | Envelope<typeof EventType.SkillLoaded, SkillLoadedData>
  | Envelope<typeof EventType.SkillSkipped, SkillSkippedData>
  | Envelope<typeof EventType.McpToolDrift, McpToolDriftData>
  | Envelope<typeof EventType.McpToolSkipped, McpToolSkippedData>
  | Envelope<typeof EventType.KnowledgeSkipped, KnowledgeSkippedData>;

/** 后端将来新增的事件类型（规则 3）—— 解析后但本前端还不认识的，走这里。 */
export type UnknownTraceEvent = Envelope<string, Record<string, unknown>>;

export type AnyTraceEvent = TraceEvent | UnknownTraceEvent;

/** 运行时校验：只认信封结构，不校验 data —— data 只增字段，严校验反而会误伤。 */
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

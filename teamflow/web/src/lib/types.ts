/** 后端接口的形状（atlas_teamflow/api/views.py）。uuid 都是字符串，时间是 ISO 8601。 */

import type { Level } from "@atlas/web-core";

export type { Level };
export type MarketLevel = "maintain" | "view";

export interface Me {
  id: string;
  name: string;
  tenant_id: string;
  operations: string[];
  menus: unknown[];
  system_tenant: boolean;
  all_teams_level: Level;
  market: MarketLevel;
}

/** 会增长的列表分页返回：一页 + 总数 */
export interface Paged<T> {
  data: T[];
  total: number;
}

export interface Person {
  id: string;
  name: string;
  account?: string;
  dept?: string | null;
}

// ───────────────────────────── 团队

export interface Team {
  id: string;
  name: string;
  description: string | null;
  status: "active" | "archived";
  version: number;
  my_level: Level | null;
  created_at: string;
}

export interface TeamMember {
  id: string;
  name: string;
  account: string;
  level: Level;
}

/** 用户中心里团队这条数据的授权行（人或部门）：改级别、移除按授权行。 */
export interface TeamGrant {
  id: string;
  subject: { type: "USER" | "DEPT"; id: string; name?: string };
  permission: Level;
  include_sub?: boolean;
}

export interface TeamMembers {
  grants: TeamGrant[];
  members: TeamMember[];
}

export interface TeamAgent {
  id: string;
  atlas_agent_id: string;
  name: string;
  kind: string;
  model: string | null;
  description: string | null;
  available: boolean;
  added_by: string;
  synced_at: string | null;
  stats: { working: number; passed: number; avg_rounds: number | null };
  /** 团队列表才带：本团队项目里给带表单的模板担任了角色（要能读、改流程信息） */
  on_form_templates?: boolean;
}

export interface AgentCard {
  atlas_agent_id: string;
  name: string;
  kind: string;
  model: string | null;
  description: string | null;
  skills: string[];
  available: boolean;
  /** 挂了 TeamFlow 的 MCP 服务（读表单、改表单）；没挂只提示：能干活，不能自己填表单 */
  has_form_tools?: boolean;
}

export interface AgentCandidate extends AgentCard {
  added: boolean;
}

export interface TeamChannels {
  wecom: boolean;
  dingtalk: boolean;
  email_digest: boolean;
}

// ───────────────────────────── 流程结构（模板草稿、版本、市场版本共用）

export type Rule = "any" | "all";

export interface ReviewSpec {
  roles: string[];
  rule: Rule;
}

export interface NodeSpec {
  name: string;
  instructions: string;
  exec_role: string;
  admit: ReviewSpec | null;
  exit: ReviewSpec;
}

export type Step = { type: "node"; id: string } | { type: "parallel"; tracks: { nodes: string[] }[] };

export interface Structure {
  roles: Record<string, string>;
  flow: Step[];
  nodes: Record<string, NodeSpec>;
  /** 流程表单（字段 + 规则）；已发布的旧版本没有 = 空表单 */
  form?: FormDef;
}

export interface Issue {
  level: "error" | "warn";
  message: string;
  node: string | null;
  /** 结构里哪一项；表单的问题是 "form"，form_field 是字段标识 */
  field: string | null;
  form_field?: string | null;
}

// ───────────────────────────── 流程表单（atlas_teamflow/structure/form.py）

export type FieldType = "text" | "textarea" | "number" | "date" | "select" | "multiselect" | "boolean" | "member" | "url" | "file";

export interface FormField {
  /** 标识：值按它存；名称：接口、MCP 工具、页面上都按它认字段。都在表单内唯一 */
  key: string;
  label: string;
  type: FieldType;
  help?: string;
  default?: unknown;
  max_length?: number;
  unit?: string;
  min?: number | null;
  max?: number | null;
  precision?: number;
  options?: string[];
  multiple?: boolean;
}

/** 阶段：发起，或者某个节点（发起不混进节点 id） */
export type FormStage = { stage: "start" } | { stage: "node"; node: string };

/** 规则按 type 扩展：现在有 required（必填）、editable（可改） */
export type FormRule = FormStage & { type: string; fields: string[] };

export interface FormDef {
  fields: FormField[];
  rules: FormRule[];
}

/** 读表单返回的一个字段：value 存的值，input 改的时候的写法（成员写账号、是否写「是 / 否」），text 给人看的 */
export interface FormFieldView extends FormField {
  value: unknown;
  input: unknown;
  text: string | null;
}

export interface FormView {
  fields: FormFieldView[];
  rules: FormRule[];
  /** 进行中的节点还没填的必填字段（标识） */
  missing: Record<string, string[]>;
  /** 交过的必填字段：能改不能清空（标识 → 哪个阶段交过） */
  locked: Record<string, string>;
  /** 带了阶段（步骤页）：这个阶段要填和能改的字段；editable 为 null = 不限 */
  stage: (FormStage & { required: string[]; editable: string[] | null }) | null;
}

/** 表单违规（422 FORM_INVALID 的 details.violations） */
export interface FormViolation {
  field: string;
  rule: string;
  message: string;
}

// ───────────────────────────── 流程模板与市场

export interface Template {
  id: string;
  team_id: string;
  name: string;
  description: string | null;
  icon: string | null;
  status: "active" | "archived";
  latest_version_no: number;
  origin: { market_template_id: string; version: number } | null;
  updated_at: string | null;
  draft?: {
    structure: Structure;
    rev: number;
    base_version_no: number;
    editor: string | null;
    updated_at: string | null;
    /** 和最新发布版不一样（没发布过的算改过） */
    changed?: boolean;
  };
  versions?: { id: string; version_no: number; note: string | null; published_by: string; published_at: string }[];
  /** 模板列表里才有：步骤、有没有表单、用在哪几个项目 */
  summary?: { steps: string[]; has_form: boolean; projects: string[] };
}

export type MarketCategory = "rd" | "content" | "legal" | "data";

export interface MarketTemplate {
  id: string;
  name: string;
  category: MarketCategory;
  category_name: string;
  description: string | null;
  who: string | null;
  icon: string | null;
  color: string | null;
  status: "draft" | "listed" | "unlisted";
  latest_version: number;
  structure?: Structure;
  published_at?: string | null;
  draft?: Structure | null;
  version?: number;
  copies?: number;
  tenants?: number;
}

// ───────────────────────────── 项目

export interface Project {
  id: string;
  team_id: string;
  name: string;
  description: string | null;
  status: "active" | "archived";
  version: number;
  created_at: string;
  running?: number;
  todos?: number;
}

export interface Binding {
  template: Template;
  version_no: number;
  /** 最新发布版的结构；没发布过是 null */
  structure: Structure | null;
  roles_of_template: Record<string, string>;
  exec_roles: string[];
  assignments: Record<string, { members: string[]; agent: string | null }>;
  ready: boolean;
  missing: { role: string; what: "no_member" | "no_agent" | string }[];
  running: number;
}

export interface ProjectDetail extends Project {
  bindings: Binding[];
}

// ───────────────────────────── 流程

export type NodeStatus = "pending" | "working" | "exit_review" | "exited" | "admit_review" | "passed" | "returned";
export type ProcessStatus = "running" | "completed" | "terminated";

export interface Process {
  id: string;
  no: number;
  code: string;
  title: string;
  team_id: string;
  project_id: string;
  template_id: string;
  template_version_id: string;
  space_id: string;
  status: ProcessStatus;
  started_by: string;
  started_at: string;
  finished_at: string | null;
}

export interface ProcessRow extends Process {
  /** executors、atlas_agent_id：这一步现在谁负责（数字员工开工后是锁定的那个，之前是角色当前分配的） */
  nodes: { id: string; name: string; status: NodeStatus; round: number; executors: string[]; atlas_agent_id: string | null }[];
  /** 等我评审的步骤 */
  todos: { node_id: string; kind: "admit" | "exit" }[];
  /** 最近一条事件的时间 */
  updated_at: string | null;
}

export interface Submission {
  id: string;
  round: number;
  paths: string[];
  submitted_by: string;
  submitted_at: string;
}

export interface NodeSession {
  thread_id: string | null;
  atlas_agent_id: string | null;
  state: "active" | "taken_over" | "frozen" | "stopped" | null;
  taken_by?: string | null;
  last_run_id?: string | null;
  can_send: boolean;
}

export interface NodeRow {
  id: string;
  name: string;
  exec_role: string;
  status: NodeStatus;
  round: number;
  atlas_agent_id: string | null;
  started_at: string | null;
  passed_at: string | null;
}

export interface ProcessNode extends NodeRow {
  executors: string[];
  i_am_executor: boolean;
  session: NodeSession;
  open_review: { stage: "admit" | "exit"; reviewers: string[]; i_can_vote: boolean } | null;
  latest_submission: Submission | null;
}

export interface ProcessDetail extends Process {
  structure: Structure;
  nodes: ProcessNode[];
  roles: Record<string, string[]>;
  can_run: boolean;
  can_terminate: boolean;
}

export interface Vote {
  reviewer: string;
  decision: "approve" | "reject";
  comment: string | null;
  return_to: string | null;
  at: string;
}

export interface Review {
  id: string;
  stage: "admit" | "exit";
  round: number;
  roles: string[];
  rule: Rule;
  reviewers: string[];
  submissions: string[];
  /** 这一轮审的文件（准出是本步骤的提交，准入是上一步的提交） */
  files: string[];
  status: "open" | "approved" | "rejected" | "cancelled";
  opened_at: string;
  closed_at: string | null;
  votes: Vote[];
}

export interface Instruction {
  id: string;
  kind: "kickoff" | "revise" | "human" | "handback";
  round: number;
  author: string | null;
  /** 人写的那句话：退回后重做（revise）时的退回意见 */
  note: string | null;
  status: "queued" | "sent" | "cancelled";
  run_id: string | null;
  sent_at: string | null;
  last_error: string | null;
  created_at: string;
}

export interface NodeDetail extends NodeRow {
  process: Process;
  executors: string[];
  i_am_executor: boolean;
  session: NodeSession;
  submissions: Submission[];
  reviews: Review[];
  instructions: Instruction[];
}

export interface ProcessEvent {
  seq: number;
  type: string;
  node_id: string | null;
  actor: string | null;
  data: Record<string, unknown>;
  at: string;
}

export interface SpaceEntry {
  path: string;
  name: string;
  is_dir: boolean;
  size: number | null;
  modified_at: string | null;
  node: string | null;
  uploaded_by: string | null;
}

export interface SpaceListing {
  dir: string;
  truncated: boolean;
  /** 上传的单个文件上限（运营中心的系统参数 space.upload_max_mb） */
  upload_max_bytes: number;
  entries: SpaceEntry[];
}

// ───────────────────────────── 待办与通知

export interface Todo {
  kind: "admit" | "exit";
  process_id: string;
  process_code: string;
  process_title: string;
  project_id: string;
  team_id: string;
  node_id: string;
  node_name: string;
  since: string;
}

export interface Notification {
  id: string;
  text: string;
  link: string | null;
  read: boolean;
  at: string;
}

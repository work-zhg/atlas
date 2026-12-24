import type { Level } from "@atlas/web-core";

import type { GenericKey, ModelInterface, ParamSpec } from "@atlas/model-params-ui";

/** 运营服务和各系统运营接口的返回形状（只有元数据和数字，没有任何租户的业务内容）。 */

/** 模块级别（用户中心数据编码的「全部」级别）：只读看，读写改，Owner 还能做不可恢复的操作 */
export type { Level };

export interface ModuleAccess {
  /** 数据编码，如 OpsTenant、OpsMcp */
  code: string;
  name: string;
  /** 对应的系统；租户模块为空 */
  system: string | null;
  level: Level;
}

/** 当前运营人员（GET /api/me）：用户中心里系统租户的人 */
export interface Me {
  user: { id: string; name: string; tenant_id: string };
  modules: ModuleAccess[];
  /** 有操作码 ops:audit（内置角色「运营审计员」）：能看全部模块的运营审计 */
  can_audit: boolean;
}

export interface SystemInfo {
  code: string;
  name: string;
  capabilities: string[];
  key_configured: boolean;
  /** 这个系统的运营模块（数据编码） */
  module: string;
}

export interface OperationBrief {
  id: string;
  kind: OperationKind;
  stuck: boolean;
}

export interface Tenant {
  id: string;
  code: string;
  name: string;
  status: "active" | "suspended" | "closed";
  usable: boolean;
  max_users: number | null;
  expires_at: string | null;
  created_at: string;
  version: number;
  /** 系统租户：运营团队所在的租户，不能停用、关闭 */
  is_system?: boolean;
  users?: number;
  operation?: OperationBrief | null;
  /** 来源：开通它的操作的发起人（运营人员 / 自助注册）；不是运营中心开的为空 */
  source?: Initiator | null;
}

/** 租户列表的筛选：到期 = 启用着、30 天内到期或已经过期 */
export type TenantState = "all" | "active" | "expiring" | "suspended" | "closed";

export interface TenantPage {
  data: Tenant[];
  total: number;
  /** 各筛选的个数（全部租户的，不随搜索词变） */
  counts: Record<TenantState, number>;
}

export type Initiator = "OPERATOR" | "SIGNUP";

export type OperationKind = "OPEN" | "SUSPEND" | "RESUME" | "CLOSE" | "BACKFILL" | "SETUP";

export interface OperationStep {
  id: string;
  seq: number;
  system: string;
  action: string;
  status: "PENDING" | "DONE" | "FAILED";
  attempts: number;
  next_attempt_at: string;
  last_error: string | null;
  rejected: boolean;
  result: Record<string, unknown> | null;
  finished_at: string | null;
}

export interface Operation {
  id: string;
  tenant_id: string;
  tenant_code: string;
  kind: OperationKind;
  /** VOID：自助注册的第一步确认用户中心没建成，整次作废 */
  status: "RUNNING" | "DONE" | "VOID";
  initiator: Initiator;
  reason: string | null;
  requested_by: string | null;
  created_at: string;
  finished_at: string | null;
  stuck: boolean;
  steps: OperationStep[];
}

export interface OpenResult {
  operation: Operation;
  tenant: Tenant | null;
  admin: { id: string; account: string; name: string } | null;
  temp_password: string | null;
  message: string | null;
}

export interface AppInfo {
  id: string;
  name: string;
  code: string | null;
  icon: string | null;
  description: string | null;
  app_key: string | null;
  secret_tail: string | null;
  status: "active" | "disabled";
  is_builtin: boolean;
  /** 仅系统租户（运营中心）：只能开给系统租户 */
  system_only?: boolean;
  home_url: string | null;
  /** 企业管理员角色：给企业开通这个应用时授给首个管理员的内置角色 */
  tenant_admin_role_id?: string | null;
  created_at: string;
  version: number;
  operations?: number;
  menus?: number;
  roles?: number;
  data_types?: number;
  /** 开通了它的租户数（只有运营接口给）；产品自带的应用不用开通，为 0 */
  tenants?: number;
}

export interface OpInfo {
  id: string;
  module: string;
  code: string;
  name: string;
  source: string;
  roles?: string[];
}

export interface MenuInfo {
  id: string;
  parent_id: string | null;
  type: "dir" | "menu";
  code: string;
  name: string;
  icon: string | null;
  path: string | null;
  is_public: boolean;
  sort: number;
  source: string;
  role_count?: number;
}

export interface DataTypeInfo {
  id: string;
  app_id: string;
  code: string;
  name: string;
  description: string | null;
  data_count?: number;
}

export interface RoleInfo {
  id: string;
  app_id: string;
  code: string;
  name: string;
  description: string | null;
  is_builtin: boolean;
  shared: boolean;
  version: number;
  operation_count?: number;
  operation_ids?: string[];
  menu_ids?: string[];
}

export interface TenantApp {
  app: { id: string; name: string; code: string | null; icon: string | null; status: string };
  enabled: boolean;
  enabled_at: string | null;
}

/** 份额：null = 不限。Atlas 有三项，知识库只有存储 */
export interface Quota {
  running_runs?: number | null;
  sandboxes?: number | null;
  storage_bytes?: number | null;
}

export interface TenantUsage {
  tenant_uuid: string;
  quota: Quota;
  is_default: boolean;
  usage: { running_runs?: number; sandboxes?: number; storage_bytes?: number };
}

/** 单独定了份额的企业：份额和现在的用量 */
export type TenantQuota = Quota & { tenant_uuid: string; usage: TenantUsage["usage"]; updated_by: string; updated_at: string };

export interface Quotas {
  default: Quota;
  /** 这一页（最近改的在前） */
  tenants: TenantQuota[];
  total: number;
}

export interface CapacityTotal {
  runs_per_instance?: number;
  usage: { running_runs?: number; sandboxes?: number; storage_bytes?: number };
}

export interface AuditEntry {
  id: string;
  at: string;
  operator_id: string | null;
  operator: string | null;
  action: string;
  /** 动作的名字（后端登记） */
  action_label: string;
  /** 模块的数据编码（OpsTenant、OpsMcp……）；升级前的记录为空 */
  module: string | null;
  target: string | null;
  tenant_id: string | null;
  detail: Record<string, unknown> | null;
  outcome: "OK" | "FAILED" | "RUNNING";
  /** 跨系统的操作：做完要一会儿 */
  settles_later: boolean;
  finished_at: string | null;
}

export interface AuditCategory {
  code: string;
  label: string;
}

export interface SandboxTemplate {
  template_uuid: string;
  code: string;
  description: string;
  server: string;
  version: number;
  published_version: number | null;
  published_at: string | null;
  updated_by: string;
  yaml?: string;
  published_sha?: string | null;
  drifted?: boolean | null;
}

export interface MarketVersion {
  slug: string;
  version: number;
  status: "published" | "revoked";
  description: string;
  size_bytes: number;
  file_count: number;
  has_scripts: boolean;
  status_reason: string | null;
  published_by: string;
  published_at: string;
}

export interface MarketSkill {
  slug: string;
  latest: number | null;
  description: string | null;
  versions: MarketVersion[];
}

export interface MemoryScope {
  code: string;
  description: string;
  key_fields: string[];
  check_permission: boolean;
  data_code: string | null;
  created_at: string;
  updated_at: string;
}

/** 自助注册的注册方案：新企业的标准配置 */
export interface SignupPlan {
  apps: string[];
  /** 空 = 不限 */
  max_users: number | null;
  /** 空 = 不到期 */
  valid_days: number | null;
  /** {系统编码: 份额}；没给的系统用默认份额 */
  quotas: Record<string, Record<string, number | null>>;
  /** 初始化开关 {系统编码: {初始化项: 开 / 关}}：只存改过默认的项 */
  setup: Record<string, Record<string, boolean>>;
}

export interface SignupLimits {
  checks_per_ip_minute: number;
  submits_per_ip_hour: number;
  signups_per_day: number;
}

/** GET /api/signup/settings */
export interface SignupSettings {
  enabled: boolean;
  plan: SignupPlan;
  limits: SignupLimits;
  /** 运营人员加的保留企业代码 */
  reserved_codes: string[];
  /** 内置的保留企业代码（代码里写的 + 各系统的编码），只读 */
  builtin_reserved_codes: string[];
  terms_url: string | null;
  version: number;
  updated_by: string | null;
  updated_at: string;
}

/** 注册的状态，按开通操作算 */
export type SignupStatus = "OPENING" | "READY" | "DONE" | "VOID";

export interface SignupRecord {
  id: string;
  created_at: string;
  tenant_id: string;
  tenant_code: string;
  tenant_name: string;
  admin_account: string;
  ip: string;
  operation_id: string;
  status: SignupStatus;
}

// ═══════════════════════════════════════════════ 模型市场（模型平台的运营接口 /ops/v1/market）

export interface MarketLimit {
  /** 每分钟最多几次；null = 不限 */
  rpm: number | null;
  /** 同时最多几个请求；null = 不限 */
  concurrency: number | null;
}

export interface MarketCaps {
  /** 支持哪些接口（至少一个） */
  interfaces: ModelInterface[];
  vision: boolean;
  tools: boolean;
  thinking: "none" | "optional" | "always_on";
  context_window: number | null;
  max_output: number | null;
  /** 登记的参数：登记了什么，企业的调用方就能传什么 */
  params: ParamSpec[];
  history_thinking: "keep" | "strip";
  off_max_effort: string | null;
}

/** 参数写法（模型平台 gw_param_style）：通用参数的每个取值写成上游请求里的哪段 JSON */
export interface ParamStyle {
  code: string;
  name: string;
  description: string;
  base: string | null;
  /** {格式: {通用参数: {取值或 "*": JSON 片段}}} */
  templates: Record<string, Record<string, Record<string, unknown>>>;
  builtin: boolean;
  updated_at: string | null;
}

export interface ParamCatalog {
  generic: GenericKey[];
  styles: ParamStyle[];
}

export interface MarketPrice {
  input: string | number | null;
  cache_hit: string | number | null;
  output: string | number | null;
}

/** listed 上架中 / delisted 已下架（已添加的照常用）/ disabled 已停用（所有企业马上不能用） */
export type MarketStatus = "listed" | "delisted" | "disabled";

export interface MarketAdoption {
  id: string;
  visibility: "public" | "private";
  enabled: boolean;
  /** OPEN_DEFAULT 开通时 / TENANT 企业自己 / OPS_OFFER 运营提供 / MIGRATED 转来 */
  source: string;
  created_at: string;
  limit: MarketLimit;
  limit_overridden: boolean;
}

export interface MarketModel {
  id: string;
  name: string;
  display_name: string;
  description: string;
  caps: MarketCaps;
  price: MarketPrice;
  status: MarketStatus;
  status_text: string;
  delist_reason: string | null;
  /** 每个企业的默认上限 */
  limit: MarketLimit;
  adoption: MarketAdoption | null;
}

/** 运营人员看到的：多了上游、开通时默认添加 */
export interface OpsMarketModel extends MarketModel {
  default_adopt: boolean;
  upstream: {
    provider: string;
    endpoints: Record<string, string>;
    upstream_model: string;
    egress: "direct" | "proxy";
    first_content_timeout_s: number | null;
    /** 参数写法（编码） */
    param_style: string;
    /** 密钥末 4 位 */
    secret_masked: string | null;
    checked_at: string | null;
    check_error: string;
  };
  created_at: string;
  updated_by: string;
}

export interface ProbeResult {
  ok: boolean;
  steps: { name: string; ok: boolean; message: string }[];
  upstream_models: string[] | null;
  balance: string | null;
}

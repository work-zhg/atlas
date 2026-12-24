import type { Initiator, OperationKind, Tenant } from "@atlas/ops-ui";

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

export interface TenantApp {
  app: { id: string; name: string; code: string | null; icon: string | null; status: string };
  enabled: boolean;
  enabled_at: string | null;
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

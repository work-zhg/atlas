/** 运营服务和各系统共有的运营接口（份额）的返回形状：只有元数据和数字，没有任何租户的业务内容。
 *  某一个系统自己的类型放在它自己的运营应用里。 */
import type { Level } from "@atlas/web-core";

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

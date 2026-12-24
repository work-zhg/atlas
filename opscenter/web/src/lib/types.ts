/**
 * 运营服务和各系统运营接口的返回形状（只有元数据和数字，没有任何租户的业务内容）：由后端的接口说明
 * 生成（@atlas/api-types），这里只给页面里用的叫法。
 */
import type * as agent from "@atlas/api-types/agent";
import type * as knowledge from "@atlas/api-types/knowledge";
import type * as gen from "@atlas/api-types/opscenter";

// ───────────────────────────── 运营服务

export type {
  AuditEntryOut as AuditEntry,
  CategoryOut as AuditCategory,
  DeployedSystemOut as SystemInfo,
  LevelName as Level,
  MeOut as Me,
  OperationKind,
  OperationOut as Operation,
  SetupItemOut as SetupItem,
  SignupRecordOut as SignupRecord,
  SignupSettingsOut as SignupSettings,
  SignupStatus,
  TenantOpenedOut as OpenResult,
} from "@atlas/api-types/opscenter";

/** 企业。来源、进行中的操作只有列表给；详情页自己从操作记录里补 */
export type Tenant = gen.TenantInfo & {
  source?: gen.Initiator | null;
  operation?: gen.OperationBrief | null;
};

/** 企业列表的筛选：到期 = 启用着、30 天内到期或已经过期 */
export type TenantState = keyof gen.TenantCounts;

// ───────────────────────────── 用户中心

export type {
  AppBriefOut as AppBrief,
  DataTypeRow as DataTypeInfo,
  MenuRow as MenuInfo,
  OperationRow as OpInfo,
  OpsAppOut as AppInfo,
  OpsRoleOut as RoleInfo,
  TenantAppSwitchOut as TenantApp,
} from "@atlas/api-types/usercenter";

// ───────────────────────────── 份额：Agent 平台有三项，知识库只有存储

/** null = 不限 */
export type Quota = Partial<agent.QuotaOut>;
export type Usage = Partial<agent.UsageOut>;

/** 单独定了份额的企业：份额和现在的用量 */
export type TenantQuota = agent.TenantQuotaOut | knowledge.TenantQuotaOut;

// ───────────────────────────── Agent 平台：沙箱模板、新企业的默认内容

export type {
  GeneralAgentTemplate,
  McpServiceSpec as McpServiceDraft,
  /** 比草稿多一个 secret_tail：读出来时只给密钥末 4 位 */
  McpServiceView as McpService,
  McpToolSpec as McpTool,
  SetupOutcomeOut as SetupOutcome,
  TemplateOut as SandboxTemplate,
} from "@atlas/api-types/agent";

// ───────────────────────────── 技能市场、记忆的作用域

export type { MarketSkillOut as MarketSkill, MarketVersionOut as MarketVersion } from "@atlas/api-types/skill";
export type { ScopeOut as MemoryScope } from "@atlas/api-types/memory";

// ───────────────────────────── 模型市场

export type {
  CapsIO as MarketCaps,
  LimitIO as MarketLimit,
  MarketModelIn,
  MarketModelOut as MarketModel,
  MarketModelPatch,
  /** listed 上架中 / delisted 已下架（已添加的照常用）/ disabled 已停用（所有企业马上不能用） */
  MarketStatus,
  OpsMarketModelOut as OpsMarketModel,
  ParamCatalogOut as ParamCatalog,
  ProbeOut as ProbeResult,
  StyleOut as ParamStyle,
} from "@atlas/api-types/modelgateway";

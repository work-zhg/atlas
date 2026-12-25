import type * as agent from "@atlas/api-types/agent";
import type * as knowledge from "@atlas/api-types/knowledge";
import type * as gen from "@atlas/api-types/opscenter";

export type {
  DeployedSystemOut as SystemInfo,
  LevelName as Level,
  MeOut as Me,
} from "@atlas/api-types/opscenter";
export type { OpsAppOut as AppInfo } from "@atlas/api-types/usercenter";

export type Tenant = gen.TenantInfo & {
  source?: gen.Initiator | null;
  operation?: gen.OperationBrief | null;
};

export type TenantState = keyof gen.TenantCounts;

export type Quota = Partial<agent.QuotaOut>;
export type Usage = Partial<agent.UsageOut>;

export type TenantQuota = agent.TenantQuotaOut | knowledge.TenantQuotaOut;

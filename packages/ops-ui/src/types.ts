/** 运营服务和各系统共有的运营接口（份额）的返回形状：由后端的接口说明生成（@atlas/api-types），这里只给
 *  页面里用的叫法。某一个系统自己的类型放在它自己的运营应用里。 */
import type * as agent from "@atlas/api-types/agent";
import type * as knowledge from "@atlas/api-types/knowledge";
import type * as gen from "@atlas/api-types/opscenter";

export type {
  DeployedSystemOut as SystemInfo,
  /** 模块级别（用户中心数据编码的「全部」级别）：只读看，读写改，Owner 还能做不可恢复的操作 */
  LevelName as Level,
  MeOut as Me,
} from "@atlas/api-types/opscenter";
export type { OpsAppOut as AppInfo } from "@atlas/api-types/usercenter";

/** 企业。来源、进行中的操作只有列表给；详情页自己从操作记录里补 */
export type Tenant = gen.TenantInfo & {
  source?: gen.Initiator | null;
  operation?: gen.OperationBrief | null;
};

/** 企业列表的筛选：到期 = 启用着、30 天内到期或已经过期 */
export type TenantState = keyof gen.TenantCounts;

/** 份额：null = 不限。Agent 平台有三项，知识库只有存储 */
export type Quota = Partial<agent.QuotaOut>;
export type Usage = Partial<agent.UsageOut>;

/** 单独定了份额的企业：份额和现在的用量 */
export type TenantQuota = agent.TenantQuotaOut | knowledge.TenantQuotaOut;

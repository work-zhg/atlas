/**
 * 运营中心自己的页面用的返回形状：由后端的接口说明生成（@atlas/api-types），这里只给页面里用的叫法。
 * 各运营应用共用的（企业、系统、份额……）在 @atlas/ops-ui。
 */
export type {
  AuditEntryOut as AuditEntry,
  CategoryOut as AuditCategory,
  OperationOut as Operation,
  SetupItemOut as SetupItem,
  SignupRecordOut as SignupRecord,
  SignupSettingsOut as SignupSettings,
  SignupStatus,
  TenantOpenedOut as OpenResult,
} from "@atlas/api-types/opscenter";
export type { TenantAppSwitchOut as TenantApp } from "@atlas/api-types/usercenter";
export type { SetupOutcomeOut as SetupOutcome } from "@atlas/api-types/agent";

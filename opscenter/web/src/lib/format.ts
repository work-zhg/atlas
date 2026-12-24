import type { Initiator, OperationKind, StepAction } from "@atlas/api-types/opscenter";

export const KIND_LABEL: Record<OperationKind, string> = { OPEN: "开通", SUSPEND: "停用", RESUME: "恢复", CLOSE: "关闭", BACKFILL: "补建", SETUP: "补做初始化" };

/** 租户的来源（开通它的操作的发起人） */
export const SOURCE_LABEL: Record<Initiator, string> = { OPERATOR: "运营开通", SIGNUP: "自助注册" };

export const ACTION_LABEL: Record<StepAction, string> = {
  CREATE_TENANT: "建租户和首个管理员",
  // 自助注册：同步建企业没等到回答，后台只确认建没建成（手里没有密码，不能再建）
  CONFIRM_TENANT: "确认企业建没建成",
  CREATE: "创建",
  DELETE: "删除数据",
  // 升级前排的步骤（业务系统改成只有创建、删除之前）
  SET_QUOTA: "设份额",
  INSTALL_SKILLS: "装默认技能",
  BLOCK: "挡住入口",
  UNBLOCK: "放开入口",
  SUSPEND: "挂起",
  RESUME: "恢复",
  PURGE: "删除数据",
  DELETE_TENANT: "删除租户",
};

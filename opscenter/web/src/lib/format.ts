import type { Initiator, OperationKind, StepAction } from "@atlas/api-types/opscenter";

export const KIND_LABEL: Record<OperationKind, string> = {
  OPEN: "开通",
  SUSPEND: "停用",
  RESUME: "恢复",
  CLOSE: "关闭",
  BACKFILL: "补建",
  SETUP: "初始化",
};

export const SOURCE_LABEL: Record<Initiator, string> = { OPERATOR: "运营开通", SIGNUP: "自助注册" };

export const ACTION_LABEL: Record<StepAction, string> = {
  CREATE_TENANT: "创建企业和管理员",
  CONFIRM_TENANT: "确认创建结果",
  CREATE: "创建企业数据",
  DELETE: "删除数据",
  SET_QUOTA: "设置配额",
  INSTALL_SKILLS: "安装默认技能",
  BLOCK: "禁止登录",
  UNBLOCK: "恢复登录",
  SUSPEND: "暂停服务",
  RESUME: "恢复服务",
  PURGE: "删除数据",
  DELETE_TENANT: "删除企业",
};

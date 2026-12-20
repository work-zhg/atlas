/** 一个通用参数（模型平台 param-catalog 的 generic）：含义固定，登记时只能收窄 */
export interface GenericKey {
  key: string;
  type: ParamType;
  label: string;
  description: string;
  choices?: string[] | null;
  /** 枚举每个取值给人看的说法 */
  choice_labels?: Record<string, string> | null;
  minimum?: number | null;
  maximum?: number | null;
  /** 没有自己的写法，只在别的参数的片段里当占位符（思考额度） */
  placeholder_only?: boolean;
}

export type ParamType = "enum" | "int" | "float" | "bool" | "string";

/** 模型登记的一个参数（模型网关 shared/params.py 的 ParamSpec） */
export interface ParamSpec {
  key: string;
  custom?: boolean;
  /** 定制参数才填；通用参数跟着通用参数走 */
  type?: ParamType;
  choices?: (string | number | boolean)[];
  minimum?: number | null;
  maximum?: number | null;
  /** 调用方没给时模型平台补的值；不填 = 不传，用厂商自己的默认 */
  default?: string | number | boolean | null;
  label?: string;
  description?: string;
  /** 定制参数：写到上游请求的哪个字段（点分路径） */
  field?: string;
  /** 定制参数：只用于哪些账号的线路（账号 id）；空 = 全部 */
  accounts?: string[];
}

/** 模型支持的接口 */
export type ModelInterface = "chat" | "embedding" | "rerank";

export const INTERFACE_LABEL: Record<ModelInterface, string> = {
  chat: "对话",
  embedding: "向量",
  rerank: "重排",
};

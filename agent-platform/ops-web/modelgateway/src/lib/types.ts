import type { GenericKey, ModelInterface, ParamSpec } from "@atlas/model-params-ui";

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

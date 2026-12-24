import type { GenericKeyOut, Interface, ParamSpecIOInput, ThinkingSupport, ValueType } from "@atlas/api-types/modelgateway";

/** 一个通用参数（模型平台 param-catalog 的 generic）：含义固定，登记时只能收窄 */
export type GenericKey = GenericKeyOut;

export type ParamType = ValueType;

/** 模型登记的一个参数：编辑时可以只填一部分，读出来的（每项都有）也能直接放进来 */
export type ParamSpec = ParamSpecIOInput;

/** 模型支持的接口 */
export type ModelInterface = Interface;

/** 模型的思考能力 */
export type ThinkingAbility = ThinkingSupport;

/** 企业的模型页和运营中心的模型市场用同一套叫法 */
export const THINKING_LABEL: Record<ThinkingAbility, string> = {
  none: "不支持",
  optional: "可开可关",
  always_on: "一直开着",
};
export const THINKING_OPTIONS = (Object.keys(THINKING_LABEL) as ThinkingAbility[]).map((value) => ({
  value,
  label: THINKING_LABEL[value],
}));

/** 思考力度有哪几档：模型平台的通用参数清单（param-catalog 的 generic）给，加一档不用改前端 */
export function effortOptions(generic: GenericKey[] | undefined): { value: string; label: string }[] {
  const effort = generic?.find((g) => g.key === "effort");
  return (effort?.choices ?? []).map((v) => ({
    value: v,
    label: effort?.choice_labels?.[v] ? `${effort.choice_labels[v]}（${v}）` : v,
  }));
}

export const INTERFACE_LABEL: Record<ModelInterface, string> = {
  chat: "对话",
  embedding: "向量",
  rerank: "重排",
};

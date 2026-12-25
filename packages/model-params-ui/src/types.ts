import type { GenericKeyOut, Interface, ParamSpecIOInput, ThinkingSupport, ValueType } from "@atlas/api-types/modelgateway";

export type GenericKey = GenericKeyOut;

export type ParamType = ValueType;

export type ParamSpec = ParamSpecIOInput;

export type ModelInterface = Interface;

export type ThinkingAbility = ThinkingSupport;

export const THINKING_LABEL: Record<ThinkingAbility, string> = {
  none: "不支持",
  optional: "可开可关",
  always_on: "一直开着",
};
export const THINKING_OPTIONS = (Object.keys(THINKING_LABEL) as ThinkingAbility[]).map((value) => ({
  value,
  label: THINKING_LABEL[value],
}));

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

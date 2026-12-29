import type { GenericKeyOut, Interface, ParamSpecIOInput, ThinkingSupport, ValueType } from "@atlas/api-types/modelgateway";

import { t } from "./i18n";

export type GenericKey = GenericKeyOut;

export type ParamType = ValueType;

export type ParamSpec = ParamSpecIOInput;

export type ModelInterface = Interface;

export type ThinkingAbility = ThinkingSupport;

export const THINKING_LABEL: Record<ThinkingAbility, string> = {
  none: t("common.unsupported"),
  optional: t("thinking.optional"),
  always_on: t("thinking.always"),
};
export const THINKING_OPTIONS = (Object.keys(THINKING_LABEL) as ThinkingAbility[]).map((value) => ({
  value,
  label: THINKING_LABEL[value],
}));

export function effortOptions(generic: GenericKey[] | undefined): { value: string; label: string }[] {
  const effort = generic?.find((g) => g.key === "effort");
  return (effort?.choices ?? []).map((v) => ({
    value: v,
    label: effort?.choice_labels?.[v] ? t("param.withNote", { name: effort.choice_labels[v], note: v }) : v,
  }));
}

export const INTERFACE_LABEL: Record<ModelInterface, string> = {
  chat: t("model.chat"),
  embedding: t("model.embedding"),
  rerank: t("model.rerank"),
};

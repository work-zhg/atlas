import { t } from "@/i18n";
import type { ResolvedSpec } from "./spec-defaults";

type Key = keyof ResolvedSpec;

const FIELD_LABEL: Partial<Record<Key, string>> = {
  system_prompt: t("studio.persona"),
  model: t("common.model"),
  tool_names: t("studio.tools"),
  skills: t("common.skill"),
  knowledge: t("studio.knowledge"),
  subagents: t("field.subAgents"),
  suggested_questions: t("studio.suggested"),
  completion: t("studio.completion"),
  limits: t("field.limits"),
  cli: t("studio.runtime"),
  browser: t("device.browser"),
  inspect_screenshot: t("studio.vision"),
  auto_select: t("studio.autoSelect"),
};

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export interface Merged {
  spec: ResolvedSpec;
  mine: string[];
  clashes: string[];
}

export function mergeSpec(base: ResolvedSpec, mine: ResolvedSpec, theirs: ResolvedSpec): Merged {
  const keys = [...new Set([...Object.keys(base), ...Object.keys(mine), ...Object.keys(theirs)])] as Key[];
  const changed = keys.filter((k) => !same(base[k], mine[k]));
  const clashes = changed.filter((k) => !same(base[k], theirs[k]) && !same(mine[k], theirs[k]));
  const label = (ks: Key[]) => [...new Set(ks.map((k) => FIELD_LABEL[k] ?? t("field.other")))];
  return {
    spec: { ...theirs, ...Object.fromEntries(changed.map((k) => [k, mine[k]])) },
    mine: label(changed),
    clashes: label(clashes),
  };
}

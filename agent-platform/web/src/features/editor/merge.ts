import type { ResolvedSpec } from "./spec-defaults";

type Key = keyof ResolvedSpec;

const FIELD_LABEL: Partial<Record<Key, string>> = {
  system_prompt: "人设与指令",
  model: "模型",
  tool_names: "工具",
  skills: "技能",
  knowledge: "知识",
  subagents: "协作的智能体",
  suggested_questions: "推荐问题",
  limits: "运行上限",
  cli: "运行环境",
  browser: "浏览器",
  inspect_screenshot: "识图",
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
  const label = (ks: Key[]) => [...new Set(ks.map((k) => FIELD_LABEL[k] ?? "其他设置"))];
  return {
    spec: { ...theirs, ...Object.fromEntries(changed.map((k) => [k, mine[k]])) },
    mine: label(changed),
    clashes: label(clashes),
  };
}

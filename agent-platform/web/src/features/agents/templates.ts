import type { AgentTemplate } from "@/api/agents";
import type { AgentCreate } from "@/api/types";

export function newSlug(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}`;
}

export type CliWhere = "pod" | "device";

export const DEFAULT_PROJECT_DIR = "~/atlas-projects";

const LOCAL_CODER_PROMPT = `你在使用者自己的电脑上工作，项目目录里的代码就是他正在开发的项目。
改动前先说明要改什么；跑测试时优先用项目自带的脚本。`;

type Spec = AgentCreate["spec"];

export function placeOn(spec: Spec, where: CliWhere): Spec {
  if (where === "pod" || !spec.cli) return spec;
  return {
    ...spec,
    system_prompt: spec.system_prompt || LOCAL_CODER_PROMPT,
    cli: { ...spec.cli, placement: "device", image: "", adapter: "", default_project_dir: DEFAULT_PROJECT_DIR },
  };
}

export const isCliTemplate = (t: AgentTemplate) => t.spec.kind === "cli";

export function createBody(t: AgentTemplate, name: string, model: string, where: CliWhere = "pod"): AgentCreate {
  const onDevice = where === "device" && isCliTemplate(t);
  const spec: Spec = { ...t.spec, model: { ...t.spec.model, model } };
  return {
    slug: newSlug(t.id === "blank" ? "agent" : onDevice ? "local-coder" : t.id),
    name,
    description: onDevice ? "用你电脑上的 Claude Code 改你电脑上的项目" : t.id === "blank" ? "" : t.description,
    avatar_key: t.avatar_key,
    spec: onDevice ? placeOn(spec, where) : spec,
  } as AgentCreate;
}

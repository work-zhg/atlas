import { t } from "@/i18n";
import type { AgentTemplate } from "@/api/agents";
import type { AgentCreate } from "@/api/types";

export function newSlug(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}`;
}

export type CliWhere = "pod" | "device";

export const DEFAULT_PROJECT_DIR = "~/atlas-projects";

const LOCAL_CODER_PROMPT = t("agent.localPrompt");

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

export function createBody(agentTemplate: AgentTemplate, name: string, model: string, where: CliWhere = "pod"): AgentCreate {
  const onDevice = where === "device" && isCliTemplate(agentTemplate);
  const spec: Spec = { ...agentTemplate.spec, model: { ...agentTemplate.spec.model, model } };
  return {
    slug: newSlug(agentTemplate.id === "blank" ? "agent" : onDevice ? "local-coder" : agentTemplate.id),
    name,
    description: onDevice ? t("agent.localDescription") : agentTemplate.id === "blank" ? "" : agentTemplate.description,
    avatar_key: agentTemplate.avatar_key,
    spec: onDevice ? placeOn(spec, where) : spec,
  } as AgentCreate;
}

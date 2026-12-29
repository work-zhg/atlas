import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as ModelGateway } from "@atlas/api-types/modelgateway";
import type { paths as Skill } from "@atlas/api-types/skill";
import { opsOf, useAccess } from "@atlas/ops-ui";
import { useQuery } from "@tanstack/react-query";

import { t } from "@/i18n";

export type {
  GeneralAgentTemplate,
  McpServiceSpec as McpServiceDraft,
  McpServiceView as McpService,
  McpToolSpec as McpTool,
} from "@atlas/api-types/agent";

export const agent = opsOf<Agent>("atlas");
export const market = opsOf<ModelGateway>("modelgateway");
export const skill = opsOf<Skill>("skill");

export const SAVED = t("template.saved");

export const KEY = {
  skills: ["template", "skills"],
  mcp: ["template", "mcp-services"],
  agent: ["template", "general-agent"],
  models: ["model-market"],
} as const;

export function useCan(system: string) {
  const acc = useAccess();
  const module = acc.moduleOf(system);
  return { read: acc.read(module), write: acc.write(module) };
}

export const useSkills = (enabled = true) =>
  useQuery({ queryKey: KEY.skills, queryFn: () => agent.get("/tenant-setup/skills"), enabled });
export const useMcp = (enabled = true) =>
  useQuery({ queryKey: KEY.mcp, queryFn: () => agent.get("/tenant-setup/mcp-services"), enabled });
export const useGeneralAgent = (enabled = true) =>
  useQuery({ queryKey: KEY.agent, queryFn: () => agent.get("/tenant-setup/general-agent"), enabled });
export const useModels = (enabled = true) =>
  useQuery({ queryKey: KEY.models, queryFn: () => market.get("/market/models"), enabled });

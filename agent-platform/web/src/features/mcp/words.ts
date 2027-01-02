import type { GwKind, GwScope, GwService, GwTool } from "@/api/mcp-gateway";
import type { Step } from "@/components/flow/Flow";
import { t } from "@/i18n";

export const CONNECT_STEPS: readonly Step[] = [
  { title: t("connect.stepService"), hint: t("connect.stepServiceHint") },
  { title: t("connect.stepTools"), hint: t("connect.stepToolsHint") },
  { title: t("connect.stepScope"), hint: t("connect.stepScopeHint") },
];

interface KindWords {
  title: string;
  hint: string;
  address: string;
  example: string;
  addressHint: string;
}

export const KINDS: Record<GwKind, KindWords> = {
  mcp: {
    title: t("connect.mcp"),
    hint: t("connect.mcpHint"),
    address: t("connect.address"),
    example: "https://example.com/mcp",
    addressHint: t("connect.mcpAddressHint"),
  },
  rest: {
    title: t("connect.rest"),
    hint: t("connect.restHint"),
    address: t("connect.document"),
    example: "https://example.com/openapi.json",
    addressHint: t("connect.documentHint"),
  },
  grpc: {
    title: t("connect.grpc"),
    hint: t("connect.grpcHint"),
    address: t("connect.address"),
    example: "example.com:9090",
    addressHint: t("connect.grpcAddressHint"),
  },
};

const text = (value: unknown) => (typeof value === "string" ? value : "");

export function addressOf(service: GwService): { label: string; value: string } {
  const at = service.manage?.connection ?? {};
  const { address } = KINDS[service.kind];
  switch (service.kind) {
    case "mcp":
      return { label: address, value: text(at.url) };
    case "grpc":
      return { label: address, value: text(at.address) };
    default:
      return at.spec_url
        ? { label: address, value: text(at.spec_url) }
        : { label: t("connect.baseUrl"), value: text(at.base_url) };
  }
}

export const baseUrlOf = (service: GwService) => text(service.manage?.connection.base_url);
export const specUrlOf = (service: GwService) => text(service.manage?.connection.spec_url);

export const aboutTool = (tool: GwTool) => [tool.scene, tool.description].filter(Boolean).join("\n");

export const isOn = (tool: GwTool) => tool.status === "active";

interface Reach {
  everyone: boolean;
  agents: number;
  people: number;
}

export const reachOfService = ({ everyone, agents, manage }: GwService): Reach => ({
  everyone,
  agents: agents.length,
  people: manage?.people ?? 0,
});

export const agentsOf = (scope?: GwScope) =>
  (scope?.members ?? []).filter((one) => one.kind === "agent").map((one) => one.name);

export const reachOf = ({ everyone, members }: GwScope): Reach => {
  const agents = members.filter((one) => one.kind === "agent").length;
  return { everyone, agents, people: members.length - agents };
};

export const hasScope = ({ everyone, members }: GwScope) => everyone || members.length > 0;

export function scopeText({ everyone, agents, people }: Reach): string {
  if (everyone) return t("scope.everyone");
  return [
    agents > 0 && t("scope.agentCount", { count: agents }),
    people > 0 && t("scope.peopleCount", { count: people }),
  ]
    .filter(Boolean)
    .join(t("common.listSeparator"));
}

export const ownersText = (service: GwService) =>
  service.owners.map((one) => one.name).join(t("common.listSeparator")) || t("mcp.admins");

import { t } from "@/i18n";
import type { AgentSpecIn, ModelInfo } from "@/api/types";

export const CHART_TOOL = "chart";

export const CLARIFY_TEMPLATE = t("studio.clarifyTemplate");

export type ResolvedSpec = AgentSpecIn;

export function reconcileModelSpec(
  spec: AgentSpecIn["model"],
  info: ModelInfo | undefined,
): AgentSpecIn["model"] {
  if (!info) return spec;

  const next = { ...spec };
  const keys = new Set(info.params.map((p) => p.key));
  next.params = Object.fromEntries(Object.entries(spec.params ?? {}).filter(([k]) => keys.has(k)));
  if (next.max_output_tokens > info.max_output_tokens) {
    next.max_output_tokens = info.max_output_tokens;
  }
  return next;
}

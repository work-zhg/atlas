import type { AgentSpecIn, ModelInfo } from "@/api/types";

export const CHART_TOOL = "chart";

export const CLARIFY_TEMPLATE = `## 需求澄清
你做的东西可选方案很多。用户的需求只有一两句话时，开工前先用 ask_user_question 确认下面几项里还不清楚的
（最多 4 项，挑对结果影响最大的；用户已经说清楚的不要再问）：
- 【维度一】：选项 A / 选项 B / 选项 C
- 【维度二】：……
- 【维度三】：……
需求已经足够具体时直接做，在回复开头列出你做的假设。`;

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

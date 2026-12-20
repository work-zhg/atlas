import type { AgentSpecIn, ModelInfo } from "@/api/types";

/** 图表的内置工具名（与后端 tool_names.CHART_TOOL 一致；模型侧叫 render_chart） */
export const CHART_TOOL = "chart";

/**
 * 系统提示词里的「需求澄清」模板（设计 6.2）。通用的「何时问、怎么问」已经在工具说明里，
 * 这里只放这个领域该问哪几项 —— 作者把占位换成自己领域的清单。
 */
export const CLARIFY_TEMPLATE = `## 需求澄清
你做的东西可选方案很多。用户的需求只有一两句话时，开工前先用 ask_user_question 确认下面几项里还不清楚的
（最多 4 项，挑对结果影响最大的；用户已经说清楚的不要再问）：
- 【维度一】：选项 A / 选项 B / 选项 C
- 【维度二】：……
- 【维度三】：……
需求已经足够具体时直接做，在回复开头列出你做的假设。`;

/**
 * 编辑器内部用的 spec —— 把 tool_names / subagents / limits / compaction 的可选性去掉。
 *
 * 它们在生成类型里是可选的，因为后端用了 default_factory，OpenAPI 里就不在 required 列表中。
 * 但后端给出的 spec 都按默认值补齐了（schemas/agent.py 的 filled_spec；新建用的模板也是后端给的），
 * 全程不会是 undefined，让每个读取点都写 `?.` 只是噪音。默认值只在后端有一份，这里不再写。
 */
export type ResolvedSpec = AgentSpecIn & {
  tool_names: string[];
  skills: NonNullable<AgentSpecIn["skills"]>;
  subagents: NonNullable<AgentSpecIn["subagents"]>;
  limits: NonNullable<AgentSpecIn["limits"]>;
  compaction: NonNullable<AgentSpecIn["compaction"]>;
  approval: NonNullable<AgentSpecIn["approval"]>;
};

/**
 * 换模型时只留新模型登记了的参数，回答长度不超过新模型的上限。
 *
 * 参数是按原来的模型设的：原来那个模型的定制参数（厂商私有的能力）不能带到别的模型上；
 * 通用参数（思考、温度……）新模型也登记了就留着。没登记的就算提交了，模型平台也会去掉。
 */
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

/**
 * 一个 agent 所挂技能描述的总长上限 —— 与后端 Settings.skill_index_budget_chars 的
 * 默认值一致（描述常驻每一轮上下文，doc/skill-mcp-backend-design.html §7.2）。
 * 超了保存会被拒；这里只是提前让人看见。
 */
export const SKILL_INDEX_BUDGET = 2000;

/**
 * 创建智能体时的起点。模板只是一份预填好的配置：建出来就是普通智能体，之后随便改。
 *
 * ★ 模板和默认值都在后端（GET /v1/agents/templates）：「通用助手」和新租户初始化是同一份，
 *   运营在运营中心改了这里就跟着变。这里只管填模型、选运行位置、拼请求体。
 */
import type { AgentTemplate } from "@/api/agents";
import type { AgentCreate } from "@/api/types";

/** 标识：名字的拼音我们不做，用模板 + 时间戳，保证不撞 */
export function newSlug(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}`;
}

/** CLI 智能体跑在哪：平台的会话 Pod，或使用者自己的电脑。建好后不能改 */
export type CliWhere = "pod" | "device";

/** 本机 CLI 的默认项目地址：新对话、被委派时的目录都是「它 / 对话 id」 */
export const DEFAULT_PROJECT_DIR = "~/atlas-projects";

const LOCAL_CODER_PROMPT = `你在使用者自己的电脑上工作，项目目录里的代码就是他正在开发的项目。
改动前先说明要改什么；跑测试时优先用项目自带的脚本。`;

type Spec = AgentCreate["spec"];

/** 编程助手放到使用者自己的电脑上（本机 CLI 方案 §2.1）：没有镜像，用电脑上装好的 CLI */
export function placeOn(spec: Spec, where: CliWhere): Spec {
  if (where === "pod" || !spec.cli) return spec;
  return {
    ...spec,
    system_prompt: spec.system_prompt || LOCAL_CODER_PROMPT,
    cli: { ...spec.cli, placement: "device", image: "", adapter: "", default_project_dir: DEFAULT_PROJECT_DIR },
  };
}

/** CLI 模板（编程助手）才有「在哪里运行」 */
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

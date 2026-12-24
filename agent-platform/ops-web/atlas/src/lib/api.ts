import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as Skill } from "@atlas/api-types/skill";
import { opsOf } from "@atlas/ops-ui";

/** Agent 平台：沙箱模板、新企业的默认内容 */
export const agentOps = (system: string) => opsOf<Agent>(system);

/** 技能市场：挑给新企业装的技能 */
export const skillOps = (system: string) => opsOf<Skill>(system);

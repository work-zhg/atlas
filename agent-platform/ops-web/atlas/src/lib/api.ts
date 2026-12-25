import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as Skill } from "@atlas/api-types/skill";
import { opsOf } from "@atlas/ops-ui";

export const agentOps = (system: string) => opsOf<Agent>(system);

export const skillOps = (system: string) => opsOf<Skill>(system);

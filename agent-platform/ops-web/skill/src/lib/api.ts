import type { paths as Skill } from "@atlas/api-types/skill";
import { opsOf } from "@atlas/ops-ui";

export const skillOps = (system: string) => opsOf<Skill>(system);

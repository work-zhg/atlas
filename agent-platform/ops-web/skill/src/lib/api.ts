import type { paths } from "@atlas/api-types/skill";
import { opsOf } from "@atlas/ops-ui";

export const SYSTEM = "skill";
export const skill = opsOf<paths>(SYSTEM);

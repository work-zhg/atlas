import type { paths } from "@atlas/api-types/memory";
import { opsOf } from "@atlas/ops-ui";

export const SYSTEM = "memory";
export const memory = opsOf<paths>(SYSTEM);

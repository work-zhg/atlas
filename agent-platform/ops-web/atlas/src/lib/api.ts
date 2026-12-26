import type { paths } from "@atlas/api-types/agent";
import { opsOf } from "@atlas/ops-ui";

export const SYSTEM = "atlas";
export const agent = opsOf<paths>(SYSTEM);

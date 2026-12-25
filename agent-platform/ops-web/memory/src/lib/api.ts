import type { paths as Memory } from "@atlas/api-types/memory";
import { opsOf } from "@atlas/ops-ui";

export const memoryOps = (system: string) => opsOf<Memory>(system);

import type { paths as Memory } from "@atlas/api-types/memory";
import { opsOf } from "@atlas/ops-ui";

/** 记忆的作用域 */
export const memoryOps = (system: string) => opsOf<Memory>(system);

import type { paths as LogQuery } from "@atlas/api-types/logquery";
import { opsOf } from "@atlas/ops-ui";

export const logOps = (system: string) => opsOf<LogQuery>(system);

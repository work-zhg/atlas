import type { paths as LogQuery } from "@atlas/api-types/logquery";
import { opsOf } from "@atlas/ops-ui";

/** 日志查询自己的接口 */
export const logOps = (system: string) => opsOf<LogQuery>(system);

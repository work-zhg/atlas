import type { paths as Monitoring } from "@atlas/api-types/monitoring";
import { opsOf } from "@atlas/ops-ui";

/** 监控告警自己的接口 */
export const monitoringOps = (system: string) => opsOf<Monitoring>(system);

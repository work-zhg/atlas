import type { paths as Monitoring } from "@atlas/api-types/monitoring";
import { opsOf } from "@atlas/ops-ui";

export const monitoringOps = (system: string) => opsOf<Monitoring>(system);

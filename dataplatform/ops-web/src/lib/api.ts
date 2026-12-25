import type { paths as DataPlatform } from "@atlas/api-types/dataplatform";
import { opsOf } from "@atlas/ops-ui";

export const pipelineOps = (system: string) => opsOf<DataPlatform>(system);

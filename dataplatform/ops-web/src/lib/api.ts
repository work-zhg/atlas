import type { paths as DataPlatform } from "@atlas/api-types/dataplatform";
import { opsOf } from "@atlas/ops-ui";

/** 数据平台的同步与加工 */
export const pipelineOps = (system: string) => opsOf<DataPlatform>(system);

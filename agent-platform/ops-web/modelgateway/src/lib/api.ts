import type { paths as ModelGateway } from "@atlas/api-types/modelgateway";
import { opsOf } from "@atlas/ops-ui";

/** 模型市场、参数写法 */
export const modelOps = (system: string) => opsOf<ModelGateway>(system);

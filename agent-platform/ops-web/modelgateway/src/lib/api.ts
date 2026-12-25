import type { paths as ModelGateway } from "@atlas/api-types/modelgateway";
import { opsOf } from "@atlas/ops-ui";

export const modelOps = (system: string) => opsOf<ModelGateway>(system);

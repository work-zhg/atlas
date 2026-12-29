import type { paths } from "@atlas/api-types/kms";
import { opsOf } from "@atlas/ops-ui";

export const SYSTEM = "kms";

export const api = opsOf<paths>(SYSTEM);

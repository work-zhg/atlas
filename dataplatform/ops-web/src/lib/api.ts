import type { paths } from "@atlas/api-types/dataplatform";
import { NO_WRITE, opsOf, useAccess } from "@atlas/ops-ui";

export const SYSTEM = "dataplatform";
export const pipeline = opsOf<paths>(SYSTEM);

export function useCan() {
  const acc = useAccess();
  const write = acc.write(acc.moduleOf(SYSTEM));
  return { write, hint: write ? undefined : NO_WRITE };
}

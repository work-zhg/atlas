import type { paths } from "@atlas/api-types/monitoring";
import { NO_OWNER, NO_WRITE, opsOf, useAccess } from "@atlas/ops-ui";

export const SYSTEM = "monitoring";
export const monitoring = opsOf<paths>(SYSTEM);

export function useCan() {
  const acc = useAccess();
  const module = acc.moduleOf(SYSTEM);
  const write = acc.write(module);
  const own = acc.owner(module);
  return { write, hint: write ? undefined : NO_WRITE, own, ownHint: own ? undefined : NO_OWNER };
}

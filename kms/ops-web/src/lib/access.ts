import { NO_OWNER, NO_WRITE, useAccess } from "@atlas/ops-ui";

import { SYSTEM } from "./api";

export interface Gate {
  disabled: boolean;
  title?: string;
}

const gate = (allowed: boolean, why: string): Gate => (allowed ? { disabled: false } : { disabled: true, title: why });

export function useGates(): { write: Gate; owner: Gate } {
  const acc = useAccess();
  const module = acc.moduleOf(SYSTEM);
  return { write: gate(acc.write(module), NO_WRITE), owner: gate(acc.owner(module), NO_OWNER) };
}

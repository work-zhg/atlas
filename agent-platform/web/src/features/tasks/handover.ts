import type { AnyRule } from "@/api/scheduled-tasks";

export interface TaskPrefill {
  id: string;
  name?: string;
  agent_id?: string;
  device_id?: string | null;
  instructions?: string;
  time?: AnyRule;
  timezone?: string;
  every_run?: boolean;
}

const keyOf = (id: string) => `atlas.task-draft.${id}`;

export function handOver(prefill: TaskPrefill): string {
  window.sessionStorage.setItem(keyOf(prefill.id), JSON.stringify(prefill));
  return `/tasks/new?draft=${prefill.id}`;
}

export function handedOver(id: string): TaskPrefill | null {
  const kept = window.sessionStorage.getItem(keyOf(id));
  return kept ? (JSON.parse(kept) as TaskPrefill) : null;
}

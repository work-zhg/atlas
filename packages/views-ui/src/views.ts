import type { DataView } from "./api";

export const TENANT_COLUMN = "tenant_uuid";

const SECOND = 1000;
const DAY = 86_400_000;

export function lastDays(until: string, count: number): string[] {
  const end = Date.parse(`${until.slice(0, 19)}Z`) - SECOND;
  return Array.from({ length: count }, (_, i) => new Date(end - i * DAY).toISOString().slice(0, 10));
}

export function matches(view: DataView, words: string): boolean {
  const said = [view.title, view.name, ...view.columns.flatMap((c) => [c.name, c.title])].join("\n").toLowerCase();
  return words
    .toLowerCase()
    .split(/\s+/)
    .every((word) => said.includes(word));
}

export const isLocked = (view: Pick<DataView, "kind">, column: string) => view.kind === "tenant" && column === TENANT_COLUMN;

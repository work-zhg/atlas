import type { ConversationEntry, ConversationPlan } from "./conversation";

export const LIVE_TURN = "live";

const timeOf = (entry: ConversationEntry) => Date.parse(entry.message.created_at);

export function byTurn<T extends { at: string }>(
  items: readonly T[],
  { entries, showLive }: Pick<ConversationPlan, "entries" | "showLive">,
  hasEarlier: boolean,
): Map<string, T[]> {
  const starts = entries.flatMap((e, i) => (e.kind === "user" ? [i] : []));
  const placed = new Map<string, T[]>();
  for (const item of items) {
    const at = Date.parse(item.at);
    const said = starts.filter((i) => timeOf(entries[i]!) <= at).length - 1;
    if (said < 0 && hasEarlier) continue;
    const next = starts[Math.max(said, 0) + 1];
    const end = entries[(next ?? entries.length) - 1];
    const turn = next === undefined && showLive ? LIVE_TURN : end?.message.id;
    if (turn) placed.set(turn, [...(placed.get(turn) ?? []), item]);
  }
  return placed;
}

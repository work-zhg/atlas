export type Level = "NONE" | "READ" | "WRITE" | "OWNER";

const RANK: Record<Level, number> = { NONE: 0, READ: 1, WRITE: 2, OWNER: 3 };

export function atLeast(level: Level | null | undefined, need: Level): boolean {
  return RANK[level ?? "NONE"] >= RANK[need];
}

export function higher(a: Level, b: Level): Level {
  return RANK[a] > RANK[b] ? a : b;
}

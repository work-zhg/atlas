/** 数据权限的级别（用户中心定的四级）：高的包含低的。显示成什么字由各应用自己定。 */
export type Level = "NONE" | "READ" | "WRITE" | "OWNER";

const RANK: Record<Level, number> = { NONE: 0, READ: 1, WRITE: 2, OWNER: 3 };

/** 没给级别（还没取到、没有授权）按「无」算 */
export function atLeast(level: Level | null | undefined, need: Level): boolean {
  return RANK[level ?? "NONE"] >= RANK[need];
}

export function higher(a: Level, b: Level): Level {
  return RANK[a] > RANK[b] ? a : b;
}

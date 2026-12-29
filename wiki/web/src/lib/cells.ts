export interface Range {
  r1: number;
  c1: number;
  r2: number;
  c2: number;
}

const LETTERS = 26;
const A = 65;

export function columnName(index: number): string {
  const rest = Math.floor(index / LETTERS) - 1;
  return (rest >= 0 ? columnName(rest) : "") + String.fromCharCode(A + (index % LETTERS));
}

export function cellAt(name: string): { r: number; c: number } {
  const [, letters = "A", row = "1"] = /^([A-Z]+)(\d+)$/.exec(name) ?? [];
  const column = [...letters].reduce((sum, letter) => sum * LETTERS + letter.charCodeAt(0) - A + 1, 0);
  return { r: Number(row) - 1, c: column - 1 };
}

export function rangeOf(from: { r: number; c: number }, to: { r: number; c: number }): Range {
  return { r1: Math.min(from.r, to.r), r2: Math.max(from.r, to.r), c1: Math.min(from.c, to.c), c2: Math.max(from.c, to.c) };
}

export function rangeName({ r1, c1, r2, c2 }: Range): string {
  const start = `${columnName(c1)}${r1 + 1}`;
  return r1 === r2 && c1 === c2 ? start : `${start}:${columnName(c2)}${r2 + 1}`;
}

type Rows = readonly (readonly string[])[];

export function rangeText(rows: Rows, { r1, c1, r2, c2 }: Range): string {
  return rows
    .slice(r1, r2 + 1)
    .map((row) => Array.from({ length: c2 - c1 + 1 }, (_, i) => row[c1 + i] ?? "").join("\t"))
    .join("\n");
}

const NUMBER = /^[+-]?[¥$€]?[\d,]+(\.\d+)?%?$/;

export const isNumber = (text: string) => NUMBER.test(text.trim());

const SAMPLE_ROWS = 200;
const CHAR_PX = 7.5;
const PADDING_PX = 24;
const MIN_PX = 72;
const MAX_PX = 320;

const wide = (text: string) => [...text].reduce((sum, c) => sum + (c > "\u2E7F" ? 2 : 1), 0);

export function columnWidths(rows: Rows, columns: number): number[] {
  const longest = new Array<number>(columns).fill(0);
  for (const row of rows.slice(0, SAMPLE_ROWS)) row.forEach((text, c) => (longest[c] = Math.max(longest[c] ?? 0, wide(text))));
  return longest.map((n) => Math.round(Math.min(MAX_PX, Math.max(MIN_PX, n * CHAR_PX + PADDING_PX))));
}

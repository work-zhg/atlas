import type { GwTried } from "@/api/mcp-gateway";

export type Shown = { rows: Record<string, unknown>[]; columns: string[] } | { text: string };

interface Content {
  type?: string;
  text?: string;
}

const COLUMNS_MAX = 8;
const isFlat = (one: unknown): one is Record<string, unknown> =>
  !!one && typeof one === "object" && !Array.isArray(one) && Object.values(one).every((x) => x === null || typeof x !== "object");

export const isToolError = ({ result }: GwTried) => result?.isError === true;

export function resultText({ result }: GwTried): string {
  const content = (result?.content ?? []) as Content[];
  return content.map((one) => one.text ?? JSON.stringify(one, null, 2)).join("\n");
}

export function shownOf(tried: GwTried): Shown {
  const text = resultText(tried);
  const value = tried.result?.structuredContent ?? parsed(text);
  const rows = rowsOf(value);
  if (rows) {
    const columns = [...new Set(rows.flatMap((one) => Object.keys(one)))];
    if (columns.length > 0 && columns.length <= COLUMNS_MAX) return { rows, columns };
  }
  return { text: value === undefined ? text : JSON.stringify(value, null, 2) };
}

function rowsOf(value: unknown): Record<string, unknown>[] | undefined {
  if (Array.isArray(value)) return value.length > 0 && value.every(isFlat) ? value : undefined;
  if (isFlat(value)) return [value];
  const inner = value && typeof value === "object" ? Object.values(value) : [];
  return inner.length === 1 ? rowsOf(inner[0]) : undefined;
}

function parsed(text: string): unknown {
  try {
    const value: unknown = JSON.parse(text);
    return value && typeof value === "object" ? value : undefined;
  } catch {
    return undefined;
  }
}

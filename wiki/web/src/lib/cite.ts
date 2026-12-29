import { plainText } from "./markdown";
import type { Sheet } from "./types";

const IGNORED = /[\s|*_`~#>\\-]/;

const bare = (text: string) => [...text].filter((c) => !IGNORED.test(c)).join("");

export interface Place {
  index: number;
  offset: number;
}

export function placeOf(texts: readonly string[], quote: string): { start: Place; end: Place } | null {
  const wanted = bare(plainText(quote));
  if (!wanted) return null;
  let kept = "";
  const at: Place[] = [];
  texts.forEach((text, index) => {
    for (let offset = 0; offset < text.length; offset++)
      if (!IGNORED.test(text[offset]!)) {
        kept += text[offset]!;
        at.push({ index, offset });
      }
  });
  const from = kept.indexOf(wanted);
  if (from < 0) return null;
  const last = at[from + wanted.length - 1]!;
  return { start: at[from]!, end: { index: last.index, offset: last.offset + 1 } };
}

export function rowWith(sheets: readonly Sheet[], quote: string): { sheet: number; row: number } | null {
  const wanted = bare(quote);
  if (!wanted) return null;
  for (const [sheet, { rows }] of sheets.entries()) {
    const row = rows.findIndex((cells) => bare(cells.join("")).includes(wanted));
    if (row >= 0) return { sheet, row };
  }
  return null;
}

const NAME = "wiki-cited";

export function showCited(box: HTMLElement, quote: string): boolean {
  const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  while (walker.nextNode()) nodes.push(walker.currentNode as Text);
  const place = placeOf(
    nodes.map((n) => n.data),
    quote,
  );
  if (!place) return false;
  const range = document.createRange();
  range.setStart(nodes[place.start.index]!, place.start.offset);
  range.setEnd(nodes[place.end.index]!, place.end.offset);
  if ("highlights" in CSS) CSS.highlights.set(NAME, new Highlight(range));
  nodes[place.start.index]!.parentElement?.scrollIntoView({ block: "center" });
  return true;
}

export function clearCited(): void {
  if ("highlights" in CSS) CSS.highlights.delete(NAME);
}

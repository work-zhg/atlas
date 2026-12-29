import { type Part, type Step, stepsOf } from "./lines";
import { titleOf } from "./markdown";
import type { Line } from "./types";

export type Piece = { kind: "text"; source: string } | { kind: "lines"; lines: Line[] };

export interface MarkedArticle {
  was: string | null;
  title: string | null;
  pieces: Piece[];
}

const LEAD = /^(?:[ \t]*>)*[ \t]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+(?:\[[ xX]\][ \t]+)?)*(?:#{1,6}[ \t]+|\[\^[^\]]+\]:[ \t]+)?/;
const RULE = /^[\s>*_=-]*$/;
const LIST = /^\s*(?:[-*+]|\d{1,9}[.)])[ \t]/;
const DIVIDER = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/;
const FENCE = /^\s*(?:>\s?)*(`{3,}|~{3,})/;
const DEFINITION = /^ {0,3}\[[^\]^][^\]]*\]:/;
const HTML =
  /^ {0,3}<(?:!--|\/?(?:address|article|aside|blockquote|center|dd|details|div|dl|dt|figcaption|figure|footer|form|h[1-6]|header|hr|iframe|li|ol|p|pre|script|section|style|summary|table|tbody|td|tfoot|th|thead|tr|ul)\b)/i;
const ATOM = new RegExp(
  [
    /(?<tick>`+)(?!`)[^]+?(?<!`)\k<tick>(?!`)/,
    /!?\[(?:\\.|[^\\\]])*\](?:\((?:\\.|[^\\()]|\([^()]*\))*\)|\[[^\]]*\])/,
    /\$\$[^]+?\$\$/,
    /<[^\s<>][^<>]*>/,
    /(?<mark>\*{1,3}|_{1,3}|~~)(?=\S)[^]+?(?<=\S)\k<mark>/,
    /https?:\/\/[^\s<>]+/,
    /\\[^]/,
    /&#?\w+;/,
  ]
    .map((r) => r.source)
    .join("|"),
  "g",
);

const blank = (text: string) => !text.trim();
const leadOf = (text: string) => LEAD.exec(text)![0];
const shapeOf = (lead: string) => lead.replace(/\d+/g, "1").replace(/[*+]/g, "-");

function wrap(tag: "del" | "ins", text: string): string {
  const [, before = "", core = "", after = ""] = /^(\s*)([^]*?)(\s*)$/.exec(text)!;
  if (!core) return tag === "ins" ? text : "";
  return `${before}<${tag}>${core}</${tag}>${after}`;
}

function flagged({ text, marks }: Line): { chars: string[]; on: boolean[] } {
  const chars = [...text];
  const on = chars.map(() => false);
  for (const [start, end] of marks) on.fill(true, start, end);
  return { chars, on };
}

function woven(old: Line, now: Line): Part[] | null {
  const a = flagged(old);
  const b = flagged(now);
  const woven: Part[] = [];
  let i = [...leadOf(old.text)].length;
  let j = [...leadOf(now.text)].length;
  while (i < a.chars.length || j < b.chars.length) {
    if (a.on[i]) woven.push({ op: "-", text: a.chars[i++]! });
    else if (b.on[j]) woven.push({ op: "+", text: b.chars[j++]! });
    else if (a.chars[i] !== b.chars[j]) return null;
    else {
      woven.push({ op: " ", text: a.chars[i++]! });
      j++;
    }
  }
  return woven;
}

type Span = [from: number, to: number];

function atomsIn(chars: readonly Part[], side: "-" | "+"): Span[] {
  const at: number[] = [];
  let text = "";
  chars.forEach((c, n) => {
    if (c.op !== " " && c.op !== side) return;
    text += c.text;
    for (let k = 0; k < c.text.length; k++) at.push(n);
  });
  return [...text.matchAll(ATOM)].map((m) => [at[m.index]!, at[m.index + m[0].length - 1]! + 1]);
}

function grown([from, to]: Span, atoms: readonly Span[]): Span {
  const touching = atoms.filter(([f, t]) => f < to && t > from);
  const next: Span = [Math.min(from, ...touching.map((a) => a[0])), Math.max(to, ...touching.map((a) => a[1]))];
  return next[0] === from && next[1] === to ? next : grown(next, atoms);
}

function unbreakable(chars: readonly Part[]): Span[] {
  const atoms = [...atomsIn(chars, "-"), ...atomsIn(chars, "+")];
  return atoms.filter(([from, to]) => chars.slice(from, to).some((c) => c.op !== " ")).map((atom) => grown(atom, atoms));
}

const textOf = (chars: readonly Part[], side: "-" | "+") => chars.flatMap((c) => (c.op === " " || c.op === side ? [c.text] : [])).join("");
const changed = (chars: readonly Part[]) => wrap("del", textOf(chars, "-")) + wrap("ins", textOf(chars, "+"));

function markup(chars: readonly Part[]): string {
  const spans = unbreakable(chars);
  let out = "";
  for (let n = 0; n < chars.length; ) {
    const span = spans.find(([from]) => from === n);
    if (span) {
      out += changed(chars.slice(...span));
      n = span[1];
      continue;
    }
    const limit = Math.min(chars.length, ...spans.map(([from]) => from).filter((from) => from > n));
    const same = chars[n]!.op === " ";
    let end = n;
    while (end < limit && (chars[end]!.op === " ") === same) end++;
    const run = chars.slice(n, end);
    out += same ? textOf(run, "+") : changed(run);
    n = end;
  }
  return out;
}

function lineOf({ old, now }: Step): string[] {
  if (old && now) {
    if (old === now) return [now.text];
    const lead = leadOf(now.text);
    const chars = shapeOf(leadOf(old.text)) === shapeOf(lead) ? woven(old, now) : null;
    return chars ? [lead + markup(chars)] : [...lineOf({ old }), ...lineOf({ now })];
  }
  const { text } = (old ?? now)!;
  if (blank(text)) return [""];
  if (RULE.test(text)) return now ? [text] : [];
  const lead = leadOf(text);
  return [lead + wrap(old ? "del" : "ins", text.slice(lead.length))];
}

function cellsOf(chars: readonly Part[]): Part[][] {
  const cells: Part[][] = [[]];
  chars.forEach((c, n) => {
    if (c.text === "|" && chars[n - 1]?.text !== "\\") cells.push([]);
    else cells.at(-1)!.push(c);
  });
  if (cells.length > 1 && !textOf(cells[0]!, "+").trim() && !textOf(cells[0]!, "-").trim()) cells.shift();
  if (cells.length > 1 && !textOf(cells.at(-1)!, "+").trim() && !textOf(cells.at(-1)!, "-").trim()) cells.pop();
  return cells;
}

const charsOf = (text: string, op: Part["op"]) => [...text].map((c): Part => ({ op: c === "|" ? " " : op, text: c }));
const width = (row: string | undefined) => (row === undefined ? 0 : cellsOf(charsOf(row, " ")).length);
const rowOf = (chars: readonly Part[]) => `| ${cellsOf(chars).map((c) => markup(c).trim()).join(" | ")} |`;

function tableRow({ old, now }: Step): string[] {
  if (old && now) {
    if (old === now) return [now.text];
    const chars = woven(old, now);
    const whole = chars?.every((c) => c.op === " " || c.text !== "|");
    return chars && whole ? [rowOf(chars)] : [...tableRow({ old }), ...tableRow({ now })];
  }
  const { text } = (old ?? now)!;
  if (DIVIDER.test(text)) return [text];
  return [rowOf(charsOf(text, old ? "-" : "+"))];
}

const isDivider = ({ old, now }: Step) => DIVIDER.test((now ?? old)!.text) && (now ?? old)!.text.includes("-");
const sameSides = (a: Step, b: Step) => !!a.old === !!b.old && !!a.now === !!b.now;

function tableOf(block: readonly Step[]): string[] | null {
  const at = block.findIndex((s, n) => n > 0 && isDivider(s) && (now(s) ?? was(s))!.includes("|"));
  const [head, divider] = [block[at - 1], block[at]];
  if (!head || !divider || !sameSides(head, divider)) return null;
  if (divider.old !== divider.now && divider.old && divider.now) return null;
  const before = block.slice(0, at - 1);
  const table = [head, ...block.slice(at)];
  const strange = (text = "|") => !text.includes("|") || leadOf(text) !== "";
  const whole = [was, now].every((side) => width(side(head)) === width(side(divider)) && !table.some((s) => strange(side(s))));
  if (!whole || before.some((s) => (now(s) ?? was(s))!.trimStart().startsWith("|"))) return null;
  const rows = table.map(tableRow);
  return rows[0]!.length === 1 ? [...before.flatMap(lineOf), ...rows.flat()] : null;
}

const was = (s: Step) => s.old?.text;
const now = (s: Step) => s.now?.text;
const touched = (s: Step) => s.old !== s.now;
const framing = (s: Step | undefined) => !!s && !touched(s) && FENCE.test(now(s)!);
const unframed = (steps: readonly Step[]) => steps.slice(framing(steps[0]) ? 1 : 0, framing(steps.at(-1)) ? -1 : undefined);
const linesIn = (steps: readonly Step[]): Line[] => steps.flatMap(({ old, now }) => (old === now ? [now!] : [...(old ? [old] : []), ...(now ? [now] : [])]));

function rawBlocks(): (line: string) => boolean {
  let ends: ((line: string) => boolean) | null = null;
  return (line) => {
    if (ends) {
      if (ends(line)) ends = null;
      return true;
    }
    const fence = FENCE.exec(line)?.[1];
    if (fence) ends = (l) => l.replace(/^[\s>]*/, "").startsWith(fence) && /^[\s>]*[`~]+\s*$/.test(l);
    else if (line.trim() === "$$") ends = (l) => l.trim() === "$$";
    else if (HTML.test(line)) ends = blank;
    return ends !== null;
  };
}

function frontMatter(lines: readonly string[]): number {
  if (lines[0]?.replace(/^\uFEFF/, "").trimEnd() !== "---") return 0;
  return lines.findIndex((l, n) => n > 0 && /^(?:---|\.\.\.)[ \t]*$/.test(l)) + 1;
}

const NEVER = -2;

interface Side {
  skip: number;
  titleAt: number;
  title: string | null;
}

function sideOf(lines: readonly string[]): Side {
  const skip = frontMatter(lines);
  const first = lines.findIndex((l, n) => n >= skip && !blank(l.replace(/^\uFEFF/, "")));
  const title = first < 0 ? null : titleOf(lines[first]!.replace(/^\uFEFF/, ""));
  return { skip, titleAt: title === null ? NEVER : first, title };
}

export function markedArticle(lines: readonly Line[]): MarkedArticle {
  const steps = stepsOf(lines);
  const before = sideOf(steps.flatMap((s) => was(s) ?? []));
  const after = sideOf(steps.flatMap((s) => now(s) ?? []));
  const pieces: Piece[] = [];
  let source: string[] = [];
  const flush = () => {
    if (source.some((l) => !blank(l))) pieces.push({ kind: "text", source: source.join("\n") });
    source = [];
  };
  const byLine = (group: readonly Step[]) => {
    flush();
    pieces.push({ kind: "lines", lines: linesIn(unframed(group)) });
  };

  const head: Step[] = [];
  const body: Step[] = [];
  let i = 0;
  let j = 0;
  for (const step of steps) {
    const at = step.old ? i++ : -1;
    const to = step.now ? j++ : -1;
    if ((at >= 0 && at < before.skip) || (to >= 0 && to < after.skip)) head.push(step);
    else if (!touched(step)) body.push(...(to === after.titleAt ? [] : [step]));
    else {
      const old = at === before.titleAt ? undefined : step.old;
      const kept = to === after.titleAt ? undefined : step.now;
      if (old || kept) body.push({ old, now: kept });
    }
  }
  if (head.some(touched)) byLine(head);

  const rawBefore = rawBlocks();
  const rawAfter = rawBlocks();
  const kindOf = (s: Step): "raw" | "blank" | "line" => {
    const inOld = s.old !== undefined && rawBefore(s.old.text);
    const inNew = s.now !== undefined && rawAfter(s.now.text);
    if (inOld || inNew) return "raw";
    return blank(was(s) ?? "") && blank(now(s) ?? "") ? "blank" : "line";
  };
  const kinds = body.map(kindOf);
  let inList = false;
  for (let n = 0; n < body.length; ) {
    let end = n;
    while (end < body.length && kinds[end] === kinds[n]) end++;
    const group = body.slice(n, end);
    const first = (now(group[0]!) ?? was(group[0]!))!;
    const indented = /^(?: {4}|\t)/.test(first);
    if (kinds[n] === "line" && !/^\s/.test(first)) inList = false;
    const code = kinds[n] === "line" && indented && !inList;
    inList ||= group.some((s) => LIST.test((now(s) ?? was(s))!));
    const plain = !group.some(touched);
    if (plain) source.push(...group.map((s) => s.now!.text));
    else if (kinds[n] === "blank") source.push("");
    else if (kinds[n] === "raw" || code || group.some((s) => touched(s) && DEFINITION.test((now(s) ?? was(s))!))) byLine(group);
    else if (group.some(isDivider) && group.some((s) => (now(s) ?? was(s))!.includes("|"))) {
      const table = tableOf(group);
      if (table) source.push(...table);
      else byLine(group);
    } else source.push(...group.flatMap(lineOf));
    n = end;
  }
  flush();
  return { was: before.title, title: after.title, pieces };
}

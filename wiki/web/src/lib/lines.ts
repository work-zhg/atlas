import type { Hunk, Line } from "./types";

export interface Part {
  op: Line["op"];
  text: string;
}

const BREAK = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;

export function linesOf(text: string): string[] {
  const lines = text.split(BREAK);
  if (lines.at(-1) === "") lines.pop();
  return lines;
}

export function wholeFile(text: string, hunks: readonly Hunk[]): Line[] | null {
  const lines = linesOf(text);
  const whole: Line[] = [];
  let at = 0;
  const keep = (to: number) => {
    for (; at < to; at++) whole.push({ op: " ", text: lines[at]!, marks: [] });
  };
  for (const { new_start: start, lines: changed } of hunks) {
    if (start - 1 < at || start - 1 > lines.length) return null;
    keep(start - 1);
    for (const line of changed) {
      if (line.op !== "-" && lines[at++] !== line.text) return null;
      whole.push(line);
    }
  }
  keep(lines.length);
  return whole;
}

export function partsOf({ op, text, marks }: Line): Part[] {
  const chars = [...text];
  const parts: Part[] = [];
  let at = 0;
  const add = (as: Part["op"], to: number) => {
    if (to > at) parts.push({ op: as, text: chars.slice(at, to).join("") });
    at = Math.max(at, to);
  };
  for (const [start, end] of marks) {
    add(" ", start);
    add(op, end);
  }
  add(" ", chars.length);
  return parts;
}

export interface Step {
  old?: Line;
  now?: Line;
}

export function stepsOf(lines: readonly Line[]): Step[] {
  const steps: Step[] = [];
  let gone: Line[] = [];
  let came: Line[] = [];
  const settle = () => {
    for (let n = 0; n < Math.max(gone.length, came.length); n++) {
      const [old, now] = [gone[n], came[n]];
      if (old && now && (old.marks.length || now.marks.length)) steps.push({ old, now });
      else steps.push(...(old ? [{ old }] : []), ...(now ? [{ now }] : []));
    }
    [gone, came] = [[], []];
  };
  for (const line of lines) {
    if (line.op === "-") gone.push(line);
    else if (line.op === "+") came.push(line);
    else {
      settle();
      steps.push({ old: line, now: line });
    }
  }
  settle();
  return steps;
}

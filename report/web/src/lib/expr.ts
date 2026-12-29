import { t } from "../i18n";
import type { FieldKind } from "./types";

export const AGG_FNS: Record<string, string> = {
  SUM: t("promql.sum"),
  AVG: t("agg.avg"),
  COUNT: t("agg.count"),
  MIN: t("agg.min"),
  MAX: t("agg.max"),
};

export interface ExprField {
  code: string;
  label: string;
  kind: FieldKind;
  hidden?: boolean;
}

export interface Token {
  t: string;
  pos: number;
  end: number;
  v: string;
}

export class ExprError extends Error {
  constructor(
    message: string,
    readonly pos: number,
  ) {
    super(message);
  }
}

const OPS: Record<string, string> = { "×": "*", "÷": "/", "（": "(", "）": ")", "−": "-" };
const isCjk = (ch: string) => ch >= "一" && ch <= "鿿";
const isWord = (ch: string) => /[A-Za-z0-9_]/.test(ch);
const isNum = (ch: string) => /[0-9０-９.]/.test(ch);

export function lex(src: string): Token[] {
  const toks: Token[] = [];
  let i = 0;
  while (i < src.length) {
    const ch = src[i]!;
    if (/\s/.test(ch)) {
      i++;
      continue;
    }
    if (isNum(ch)) {
      let j = i;
      while (j < src.length && isNum(src[j]!)) j++;
      const one = src.slice(i, j);
      if (!/^([0-9０-９]+(\.[0-9０-９]+)?|\.[0-9０-９]+)$/.test(one)) throw new ExprError(t("expr.badNumber", { number: one }), i);
      toks.push({ t: "num", pos: i, end: j, v: one });
      i = j;
      continue;
    }
    if (/[A-Za-z_]/.test(ch)) {
      let j = i;
      while (j < src.length && isWord(src[j]!)) j++;
      toks.push({ t: "id", pos: i, end: j, v: src.slice(i, j) });
      i = j;
      continue;
    }
    if (ch === "[" || ch === "【") {
      const rel = src.slice(i + 1).search(/[\]】]/);
      if (rel < 0) throw new ExprError(t("expr.missingBracket"), i);
      toks.push({ t: "fld", pos: i, end: i + rel + 2, v: src.slice(i + 1, i + 1 + rel).trim() });
      i = i + rel + 2;
      continue;
    }
    if (isCjk(ch)) {
      let j = i;
      while (j < src.length && (isCjk(src[j]!) || isWord(src[j]!))) j++;
      toks.push({ t: "fld", pos: i, end: j, v: src.slice(i, j) });
      i = j;
      continue;
    }
    const op = OPS[ch] ?? ch;
    if ("+-*/()".includes(op)) {
      toks.push({ t: op, pos: i, end: i + 1, v: ch });
      i++;
      continue;
    }
    throw new ExprError(t("expr.badCharacter", { character: ch }), i);
  }
  toks.push({ t: "end", pos: src.length, end: src.length, v: "" });
  return toks;
}

export interface Parsed {
  ok: boolean;
  error?: string;
  pos?: number;
  warnings: string[];
  cols: string[];
}

export function check(src: string, fields: ExprField[]): Parsed {
  const out: Parsed = { ok: false, warnings: [], cols: [] };
  if (!src.trim()) return { ...out, error: t("expr.empty"), pos: 0 };
  const byName = (v: string) => fields.find((f) => f.code === v) ?? fields.find((f) => f.label === v);
  try {
    const toks = lex(src);
    let k = 0;
    let inAgg: string | null = null;
    let nAgg = 0;
    const peek = (a = 0) => toks[Math.min(k + a, toks.length - 1)]!;
    const take = (one?: string) => {
      const x = peek();
      if (one && x.t !== one) throw new ExprError(one === ")" ? t("expr.missingParen") : t("expr.expected", { token: one }), x.pos);
      k++;
      return x;
    };
    type N = { t: string; kind?: FieldKind };
    const col = (x: Token): N => {
      const f = byName(x.v);
      if (!f) throw new ExprError(t("expr.noField", { name: x.v }), x.pos);
      if (!out.cols.includes(f.code)) out.cols.push(f.code);
      return { t: "col", kind: f.kind };
    };
    const numeric = (cols: FieldKind[], fn: string, pos: number, names: string[]) => {
      cols.forEach((kind, i) => {
        if (kind !== "number") {
          const field = names[i];
          throw new ExprError(
            kind === "dimension" ? t("expr.useCountDistinct", { field, fn }) : t("expr.notNumber", { field, fn }),
            pos,
          );
        }
      });
    };
    let colsInAgg: { kind: FieldKind; name: string }[] = [];
    let divInAgg = false;
    const expr = (): N => {
      let l = term();
      while (peek().t === "+" || peek().t === "-") {
        take();
        term();
        l = { t: "bin" };
      }
      return l;
    };
    const term = (): N => {
      let l = unary();
      while (peek().t === "*" || peek().t === "/") {
        const op = take().t;
        unary();
        if (op === "/" && inAgg) divInAgg = true;
        l = { t: "bin" };
      }
      return l;
    };
    const unary = (): N => (peek().t === "-" ? (take(), unary()) : prim());
    const prim = (): N => {
      const x = peek();
      if (x.t === "num") {
        take();
        return { t: "num" };
      }
      if (x.t === "(") {
        take();
        const e = expr();
        take(")");
        return e;
      }
      if (x.t === "id" && peek(1).t === "(") {
        const fn = x.v.toUpperCase();
        if (!AGG_FNS[fn]) throw new ExprError(t("expr.badFunction", { name: x.v, functions: Object.keys(AGG_FNS).join(t("common.listSeparator")) }), x.pos);
        if (inAgg) throw new ExprError(t("expr.nested", { outer: inAgg, inner: fn }), x.pos);
        take();
        take("(");
        nAgg++;
        if (fn === "COUNT" && peek().t === "*") {
          take();
          take(")");
          return { t: "agg" };
        }
        if (fn === "COUNT" && peek().t === "id" && peek().v.toUpperCase() === "DISTINCT") {
          take();
          const one = peek();
          if (one.t !== "id" && one.t !== "fld") throw new ExprError(t("expr.distinctField"), one.pos);
          take();
          col(one);
          take(")");
          return { t: "agg" };
        }
        if (peek().t === ")") {
          const first = fields.find((f) => f.kind === "number")?.label ?? t("dataset.fields");
          throw new ExprError(t("expr.missingField", { fn, field: first }), peek().pos);
        }
        inAgg = fn;
        colsInAgg = [];
        divInAgg = false;
        expr();
        inAgg = null;
        take(")");
        if (fn !== "COUNT")
          numeric(
            colsInAgg.map((c) => c.kind),
            fn,
            x.pos,
            colsInAgg.map((c) => c.name),
          );
        if ((fn === "AVG" || fn === "SUM") && divInAgg) {
          out.warnings.push(fn === "AVG" ? t("expr.averageOfRatio") : t("expr.sumOfRatio"));
        }
        return { t: "agg" };
      }
      if (x.t === "id" || x.t === "fld") {
        const up = x.v.toUpperCase();
        if (x.t === "id" && up === "DISTINCT") throw new ExprError(t("expr.distinctOnly"), x.pos);
        if (x.t === "id" && AGG_FNS[up]) throw new ExprError(t("expr.needsParen", { fn: up }), x.pos);
        const f = byName(x.v);
        if (!f)
          throw new ExprError(
            x.t === "fld" ? t("expr.noField", { name: x.v }) : t("expr.unknownName", { name: x.v }),
            x.pos,
          );
        if (!inAgg) {
          const ex = f.kind !== "number" ? `COUNT(DISTINCT [${f.label}])` : `SUM([${f.label}])`;
          throw new ExprError(t("expr.needsAgg", { field: f.label, example: ex }), x.pos);
        }
        take();
        colsInAgg.push({ kind: f.kind, name: f.label });
        return col(x);
      }
      throw new ExprError(x.t === "end" ? t("expr.incomplete") : t("expr.unexpected", { token: x.v }), x.pos);
    };
    expr();
    const x = peek();
    if (x.t !== "end") {
      throw new ExprError(t("expr.missingOperator", { token: x.v }), x.pos);
    }
    if (!nAgg) throw new ExprError(t("expr.needsOne"), 0);
    return { ...out, ok: true };
  } catch (e) {
    if (e instanceof ExprError) return { ...out, ok: false, error: e.message, pos: e.pos, warnings: [] };
    throw e;
  }
}

export function segments(src: string): { text: string; cls: string }[] {
  let toks: Token[];
  try {
    toks = lex(src);
  } catch {
    return [{ text: src, cls: "" }];
  }
  const out: { text: string; cls: string }[] = [];
  let at = 0;
  for (const t of toks) {
    if (t.t === "end") break;
    if (t.pos > at) out.push({ text: src.slice(at, t.pos), cls: "" });
    const cls =
      t.t === "id" ? (AGG_FNS[t.v.toUpperCase()] || t.v.toUpperCase() === "DISTINCT" ? "fn" : "bad") : t.t === "fld" ? "fld" : t.t === "num" ? "num" : "op";
    out.push({ text: src.slice(t.pos, t.end), cls });
    at = t.end;
  }
  if (at < src.length) out.push({ text: src.slice(at), cls: "" });
  return out;
}

export function suggest(word: string, fields: ExprField[]): { text: string; insert: string; note: string }[] {
  const w = word.trim().toLowerCase();
  if (!w) return [];
  const fns = Object.entries(AGG_FNS)
    .filter(([fn, zh]) => fn.toLowerCase().startsWith(w) || zh.includes(word.trim()))
    .map(([fn, zh]) => ({ text: fn, insert: `${fn}(`, note: zh }));
  const fs = fields
    .filter((f) => f.label.toLowerCase().includes(w) || f.code.toLowerCase().includes(w))
    .map((f) => ({ text: f.label, insert: `[${f.label}]`, note: f.code }));
  return [...fns, ...fs].slice(0, 8);
}

export function insideAgg(src: string, cursor: number): boolean {
  let depth = 0;
  let open: number[] = [];
  const before = src.slice(0, cursor);
  for (let i = 0; i < before.length; i++) {
    const ch = before[i]!;
    if (ch === "(" || ch === "（") {
      open.push(i);
      depth++;
    } else if (ch === ")" || ch === "）") {
      open = open.slice(0, -1);
      depth--;
    }
  }
  if (depth <= 0) return false;
  const at = open[open.length - 1]!;
  return /(SUM|AVG|MIN|MAX|COUNT)\s*$/i.test(before.slice(0, at));
}

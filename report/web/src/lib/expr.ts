/**
 * 指标表达式在浏览器里的解析：编辑器边写边核对、着色、给提示。规则和报错文字和服务端
 * （atlas_report/datasets/expr.py）一样；保存时以服务端为准。
 */
import type { FieldKind } from "./types";

export const AGG_FNS: Record<string, string> = {
  SUM: "求和",
  AVG: "平均",
  COUNT: "计数",
  MIN: "取最小",
  MAX: "取最大",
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

export function lex(src: string): Token[] {
  const toks: Token[] = [];
  let i = 0;
  while (i < src.length) {
    const ch = src[i]!;
    if (/\s/.test(ch)) {
      i++;
      continue;
    }
    if (/[0-9.]/.test(ch)) {
      let j = i;
      while (j < src.length && /[0-9.]/.test(src[j]!)) j++;
      const t = src.slice(i, j);
      if (!/^(\d+(\.\d+)?|\.\d+)$/.test(t)) throw new ExprError(`数字「${t}」写得不对`, i);
      toks.push({ t: "num", pos: i, end: j, v: t });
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
      if (rel < 0) throw new ExprError("字段少了右方括号「]」", i);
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
    throw new ExprError(`不认识「${ch}」：只能写 [字段]、数字、函数、+ − × ÷ 和括号`, i);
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
  isRatio: boolean;
}

/** 只核对，不出语法树（SQL 在服务端生成） */
export function check(src: string, fields: ExprField[]): Parsed {
  const out: Parsed = { ok: false, warnings: [], cols: [], isRatio: false };
  if (!src.trim()) return { ...out, error: "还没写表达式", pos: 0 };
  const byName = (v: string) => fields.find((f) => f.code === v) ?? fields.find((f) => f.label === v);
  try {
    const toks = lex(src);
    let k = 0;
    let inAgg: string | null = null;
    let nAgg = 0;
    let topDiv = false;
    const peek = (a = 0) => toks[Math.min(k + a, toks.length - 1)]!;
    const take = (t?: string) => {
      const x = peek();
      if (t && x.t !== t) throw new ExprError(t === ")" ? "少了右括号「)」" : `这里应该是「${t}」`, x.pos);
      k++;
      return x;
    };
    type N = { t: string; kind?: FieldKind; div?: boolean };
    const col = (x: Token): N => {
      const f = byName(x.v);
      if (!f) throw new ExprError(`数据集里没有字段「${x.v}」`, x.pos);
      if (!out.cols.includes(f.code)) out.cols.push(f.code);
      return { t: "col", kind: f.kind };
    };
    const numeric = (cols: FieldKind[], fn: string, pos: number, names: string[]) => {
      cols.forEach((kind, i) => {
        if (kind !== "number") {
          const hint = kind === "dimension" ? `；要数有几个不同的值，用 COUNT(DISTINCT [${names[i]}])` : "";
          throw new ExprError(`[${names[i]}] 不是数值，不能${AGG_FNS[fn]}${hint}`, pos);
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
        l = { t: "bin", div: op === "/" };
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
        if (!AGG_FNS[fn]) throw new ExprError(`不支持函数「${x.v}」，能用：${Object.keys(AGG_FNS).join("、")}`, x.pos);
        if (inAgg) throw new ExprError(`函数里不能再套函数（${inAgg}(…) 里出现了 ${fn}）`, x.pos);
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
          const t = peek();
          if (t.t !== "id" && t.t !== "fld") throw new ExprError("DISTINCT 后面要写字段", t.pos);
          take();
          col(t);
          take(")");
          return { t: "agg" };
        }
        if (peek().t === ")") {
          const first = fields.find((f) => f.kind === "number")?.label ?? "字段";
          throw new ExprError(`${fn}( ) 里要写字段，比如 ${fn}([${first}])`, peek().pos);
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
          out.warnings.push(
            `${fn}( … / … ) 会先算出每一行的比率再${fn === "AVG" ? "平均" : "相加"}，卖得多的行和卖得少的行一样重。比率一般写成 SUM([分子]) / SUM([分母])。`,
          );
        }
        return { t: "agg" };
      }
      if (x.t === "id" || x.t === "fld") {
        const up = x.v.toUpperCase();
        if (x.t === "id" && up === "DISTINCT") throw new ExprError("DISTINCT 只能写在 COUNT( ) 里", x.pos);
        if (x.t === "id" && AGG_FNS[up]) throw new ExprError(`${up} 后面要跟括号，比如 ${up}([字段])`, x.pos);
        const f = byName(x.v);
        if (!f)
          throw new ExprError(
            x.t === "fld" ? `数据集里没有字段「${x.v}」` : `不认识「${x.v}」：不是函数，也不是这个数据集的字段`,
            x.pos,
          );
        if (!inAgg) {
          const ex = f.kind !== "number" ? `COUNT(DISTINCT [${f.label}])` : `SUM([${f.label}])`;
          throw new ExprError(`[${f.label}] 要放进函数里，比如 ${ex}：指标是一组行聚合出来的一个数`, x.pos);
        }
        take();
        colsInAgg.push({ kind: f.kind, name: f.label });
        return col(x);
      }
      throw new ExprError(x.t === "end" ? "表达式没写完" : `这里不该是「${x.v || x.t}」`, x.pos);
    };
    // 顶层是不是「…/…」：比率推荐百分比
    const top = toks.filter((t) => t.t === "/" || t.t === "(" || t.t === ")");
    let depth = 0;
    for (const t of top) {
      if (t.t === "(") depth++;
      else if (t.t === ")") depth--;
      else if (depth === 0) topDiv = true;
    }
    expr();
    const x = peek();
    if (x.t !== "end") {
      throw new ExprError(`「${["id", "num", "fld"].includes(x.t) ? x.v : x.t}」前面少了运算符（+ − × ÷）`, x.pos);
    }
    if (!nAgg) throw new ExprError("至少要有一个函数，比如 SUM([销售额])", 0);
    return { ...out, ok: true, isRatio: topDiv };
  } catch (e) {
    if (e instanceof ExprError) return { ...out, ok: false, error: e.message, pos: e.pos, warnings: [] };
    throw e;
  }
}

/** 着色用的片段：函数、字段、数字、运算符、其余原样 */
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

/** 打字提示：输入「求和」能找到 SUM，输入「毛」能找到「毛利」 */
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

/** 光标在不在某个函数的括号里 */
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

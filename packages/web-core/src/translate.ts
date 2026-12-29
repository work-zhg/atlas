import { createInstance, type TOptions } from "i18next";

import { locale, SOURCE_LOCALE, type Words } from "./language";
import zh from "./locales/zh-CN.json";

export type Values = Record<string, string | number | null | undefined>;
export type Piece<N> = string | N;
export type Parts<N> = Record<string, string | number | N | ((said: Piece<N>[]) => N)>;

type CommonKey = Extract<keyof typeof zh, `common.${string}`>;

export interface Translate<K extends string> {
  (key: K, values?: Values): string;
  rich: <N>(key: K, parts: Parts<N>) => Piece<N>[];
}

const HOME = "@atlas/web-core";
const words = createInstance();
void words.init({
  lng: locale(),
  fallbackLng: SOURCE_LOCALE,
  fallbackNS: HOME,
  resources: {},
  initAsync: false,
  keySeparator: false,
  nsSeparator: false,
  returnEmptyString: false,
  interpolation: { prefix: "{", suffix: "}", escapeValue: false },
});

const MARK = /<(\w+)>([\s\S]*?)<\/\1>|\{(\w+)\}/g;

function pieces<N>(text: string, parts: Parts<N>): Piece<N>[] {
  const out: Piece<N>[] = [];
  let at = 0;
  for (const mark of text.matchAll(MARK)) {
    const [whole, tag, inner = "", slot = ""] = mark;
    if (mark.index > at) out.push(text.slice(at, mark.index));
    at = mark.index + whole.length;
    if (tag) {
      const said = pieces(inner, parts);
      const wrap = parts[tag];
      if (typeof wrap === "function") out.push((wrap as (said: Piece<N>[]) => N)(said));
      else out.push(...said);
    } else {
      const value = slot in parts ? parts[slot] : whole;
      out.push(typeof value === "number" ? String(value) : (value as Piece<N>));
    }
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

export function translator<W extends Words>(name: string, chinese: W): Translate<Extract<keyof W, string> | CommonKey> {
  words.addResourceBundle(SOURCE_LOCALE, name, chinese);
  const other = globalThis.__ATLAS_LANGUAGE__?.words[name];
  if (other) words.addResourceBundle(locale(), name, other);
  const fixed = words.getFixedT(locale(), name);
  const say = (key: string, options: TOptions = {}) => String(fixed(key, options));
  const filled = (values: Values) => Object.fromEntries(Object.entries(values).map(([slot, value]) => [slot, value ?? ""]));
  const t = (key: string, values: Values = {}) => say(key, filled(values));
  t.rich = <N>(key: string, parts: Parts<N>) =>
    pieces(say(key, { ...("count" in parts ? { count: Number(parts.count) } : {}), skipInterpolation: true }), parts);
  return t;
}

export const t = translator(HOME, zh);

export function clauses(parts: string[]): string {
  const last = parts.length - 1;
  return parts.map((one, i) => (i < last ? one.replace(/\.$/, "") : one)).join(t("common.clauseSeparator"));
}

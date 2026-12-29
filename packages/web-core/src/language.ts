export type Words = Record<string, string>;

export interface Language {
  locale: string;
  words: Record<string, Words>;
}

declare global {
  var __ATLAS_LANGUAGE__: Language | undefined;
}

export const SOURCE_LOCALE = "zh-CN";
export const LOCALE_COOKIE = "uc_locale";
const COOKIE_LASTS = 365 * 24 * 3600;

export const locale = (): string => globalThis.__ATLAS_LANGUAGE__?.locale ?? SOURCE_LOCALE;

export const isChinese = (): boolean => locale() === SOURCE_LOCALE;

export function savedLocale(): string | undefined {
  return new RegExp(`(?:^|; )${LOCALE_COOKIE}=([\\w-]+)`).exec(document.cookie)?.[1];
}

export function chooseLocale(code: string): void {
  document.cookie = `${LOCALE_COOKIE}=${code}; path=/; max-age=${COOKIE_LASTS}; samesite=lax`;
  window.location.reload();
}

export const byName = (a: string, b: string): number => a.localeCompare(b, locale(), { numeric: true });

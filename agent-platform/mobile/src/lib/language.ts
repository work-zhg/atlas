import { reloadAppAsync } from "expo";
import * as SecureStore from "expo-secure-store";

import { SOURCE_LOCALE, type Words } from "@atlas/web-core/src/language";
import chatWords from "@atlas/chat-ui/src/locales/en-US.json";
import coreWords from "@atlas/web-core/src/locales/en-US.json";

import appWords from "@/locales/en-US.json";

const KEY_LANGUAGE = "atlas.language";
const WORDS: Record<string, Record<string, Words>> = {
  [SOURCE_LOCALE]: {},
  "en-US": { "@atlas/web-core": coreWords, "@atlas/chat-ui": chatWords, app: appWords },
};

const chosen = SecureStore.getItem(KEY_LANGUAGE);
const current = chosen && chosen in WORDS ? chosen : SOURCE_LOCALE;
globalThis.__ATLAS_LANGUAGE__ = { locale: current, words: WORDS[current] ?? {} };

export interface LocaleOption {
  code: string;
  name: string;
}

export async function rememberLanguage(code: string): Promise<boolean> {
  if (!(code in WORDS)) return false;
  await SecureStore.setItemAsync(KEY_LANGUAGE, code);
  return code !== current;
}

export async function switchLanguage(code: string): Promise<void> {
  if (await rememberLanguage(code)) await reloadAppAsync();
}

export async function followPhone(opened: LocaleOption[]): Promise<void> {
  if (chosen || opened.length < 2) return;
  const phone = Intl.DateTimeFormat().resolvedOptions().locale.split("-")[0];
  const code = phone === "zh" ? SOURCE_LOCALE : "en-US";
  if (opened.some((one) => one.code === code)) await switchLanguage(code);
}

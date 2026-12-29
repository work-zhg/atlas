import { afterEach, expect, it, vi } from "vitest";

import { start } from "./start";

const WORDS = "/report-ui/locales/en-US.json";
const OPENED = "/uc/api/v1/auth/locales";
const english = { app: { "file.open": "Open" } };

function browser(cookie: string, languages: string[], files: Record<string, unknown>) {
  const asked: string[] = [];
  const html = { lang: "zh-CN" };
  vi.stubGlobal("document", { cookie, documentElement: html });
  vi.stubGlobal("navigator", { languages });
  vi.stubGlobal(
    "XMLHttpRequest",
    class {
      status = 0;
      responseText = "";
      url = "";
      open(_method: string, url: string, wait: boolean) {
        expect(wait).toBe(false);
        this.url = url;
      }
      send() {
        asked.push(this.url);
        this.status = this.url in files ? 200 : 502;
        this.responseText = JSON.stringify(files[this.url] ?? "");
      }
    },
  );
  start(WORDS, OPENED);
  return { asked, lang: html.lang, language: (globalThis as { __ATLAS_LANGUAGE__?: unknown }).__ATLAS_LANGUAGE__ };
}

const opened = (...codes: string[]) => ({ [WORDS]: english, [OPENED]: { locales: codes.map((code) => ({ code })) } });

afterEach(() => vi.unstubAllGlobals());

it("选了中文的，一个请求都不多发", () => {
  const page = browser("a=1; uc_locale=zh-CN", ["en-US"], opened("zh-CN", "en-US"));
  expect(page).toEqual({ asked: [], lang: "zh-CN", language: { locale: "zh-CN", words: {} } });
});

it("选了英文的，页面脚本运行之前词条已经在了", () => {
  const page = browser("uc_locale=en-US", [], opened("zh-CN", "en-US"));
  expect(page).toEqual({ asked: [WORDS], lang: "en-US", language: { locale: "en-US", words: english } });
});

it.each([
  [["en-GB", "zh"], "en-US"],
  [["fr", "zh-TW", "en"], "zh-CN"],
  [["fr-FR"], "en-US"],
])("还没登录时看浏览器 %j", (languages, expected) => {
  expect(browser("", languages, opened("zh-CN", "en-US")).lang).toBe(expected);
});

it("英文还没开放，或者取不到，都是中文", () => {
  expect(browser("", ["en"], opened("zh-CN")).lang).toBe("zh-CN");
  expect(browser("", ["en"], {}).lang).toBe("zh-CN");
  expect(browser("uc_locale=en-US", [], {}).lang).toBe("zh-CN");
});

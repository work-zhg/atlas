export function start(words: string, opened: string): void {
  const page = globalThis as unknown as { __ATLAS_LANGUAGE__: { locale: string; words: object } };
  const source = "zh-CN";
  const other = "en-US";
  const read = (url: string) => {
    const request = new XMLHttpRequest();
    request.open("GET", url, false);
    request.send();
    return request.status === 200 ? JSON.parse(request.responseText) : null;
  };
  const guess = (): string => {
    const known = (read(opened)?.locales ?? []).map((one: { code: string }) => one.code.toLowerCase());
    if (!known.includes(other.toLowerCase())) return source;
    const wanted = (navigator.languages ?? []).map((tag) => tag.toLowerCase().split("-")[0]);
    const found = wanted.find((language) => language === "zh" || language === "en");
    return found === "zh" ? source : other;
  };
  page.__ATLAS_LANGUAGE__ = { locale: source, words: {} };
  try {
    const chosen = /(?:^|; )uc_locale=([\w-]+)/.exec(document.cookie)?.[1];
    if ((chosen ?? guess()) === other) {
      const said = read(words);
      if (said) page.__ATLAS_LANGUAGE__ = { locale: other, words: said };
    }
  } catch (error) {
    console.warn("没有取到语言设置，先用中文", error);
  }
  document.documentElement.lang = page.__ATLAS_LANGUAGE__.locale;
}

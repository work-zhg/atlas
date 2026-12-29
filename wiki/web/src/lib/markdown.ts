const FRONT_MATTER = /^\uFEFF?---\r?\n[\s\S]*?\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/;
const TITLE = /^\s*#[ \t]+(.+?)[ \t]*#*[ \t]*(?:\r?\n|$)/;

export interface Article {
  title: string | null;
  body: string;
}

export function splitArticle(text: string): Article {
  const body = text.replace(FRONT_MATTER, "").replace(/^\uFEFF/, "");
  const found = TITLE.exec(body);
  return found ? { title: plainText(found[1]!), body: body.slice(found[0].length) } : { title: null, body };
}

export function titleOf(line: string): string | null {
  const found = TITLE.exec(line);
  return found && plainText(found[1]!);
}

export function plainText(inline: string): string {
  return inline
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/(\*\*|__|~~|`)(.+?)\1/g, "$2")
    .replace(/\\([\\`*_{}[\]()#+\-.!|>~])/g, "$1");
}

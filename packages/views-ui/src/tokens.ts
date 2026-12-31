export type QueryLanguage = "sql" | "promql";
export type TokenKind = "plain" | "comment" | "string" | "keyword" | "call" | "number";

export interface Token {
  kind: TokenKind;
  text: string;
}

const KINDS: TokenKind[] = ["comment", "string", "keyword", "call", "number"];

const SQL_WORDS =
  "SELECT|FROM|WHERE|GROUP|BY|HAVING|ORDER|LIMIT|OFFSET|AS|AND|OR|NOT|IN|IS|NULL|LIKE|BETWEEN|CASE|WHEN|THEN|ELSE|END|JOIN|LEFT|RIGHT|FULL|INNER|OUTER|CROSS|ON|USING|WITH|DISTINCT|UNION|ALL|EXISTS|OVER|PARTITION|ASC|DESC|TRUE|FALSE|INTERVAL|YEAR|QUARTER|MONTH|WEEK|DAY|HOUR|MINUTE";
const PROMQL_WORDS = "by|without|on|ignoring|group_left|group_right|and|or|unless|bool|offset";

const PATTERN: Record<QueryLanguage, RegExp> = {
  sql: new RegExp(`(--[^\\n]*|/\\*[\\s\\S]*?(?:\\*/|$))|('(?:[^']|'')*'?)|\\b(${SQL_WORDS})\\b|\\b([A-Za-z_]\\w*)(?=\\()|(\\b\\d+(?:\\.\\d+)?\\b)`, "gi"),
  promql: new RegExp(`(#[^\\n]*)|("(?:[^"\\\\]|\\\\.)*"?)|\\b(${PROMQL_WORDS})\\b|\\b([a-z_]\\w*)(?=\\s*\\(|\\s+(?:by|without)\\b)|(\\b\\d+(?:\\.\\d+)?(?:ms|[smhdwy])?\\b)`, "gi"),
};

export function tokens(language: QueryLanguage, text: string): Token[] {
  const found: Token[] = [];
  let at = 0;
  for (const match of text.matchAll(PATTERN[language])) {
    if (match.index > at) found.push({ kind: "plain", text: text.slice(at, match.index) });
    const kind = KINDS[match.slice(1).findIndex((part) => part !== undefined)] ?? "plain";
    found.push({ kind, text: match[0] });
    at = match.index + match[0].length;
  }
  if (at < text.length) found.push({ kind: "plain", text: text.slice(at) });
  return found;
}

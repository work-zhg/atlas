import { describe, expect, it } from "vitest";

import { placeholderPages, redirects } from "./layout.mjs";

/** 照 Nginx 的 map 查：写在前面的先认 */
function find(lines: string[], uri: string): string | undefined {
  const hit = lines.map((line) => /^"~(.*)" (\S+);$/.exec(line)!).find((m) => new RegExp(m[1]!).test(uri));
  return hit?.[2];
}

describe("placeholderPages", () => {
  const lines = placeholderPages(
    ["index.html", "knowledge.html", "knowledge/_.html", "knowledge/_.txt", "knowledge/_/documents/_.html", "knowledge/sets/_.html"],
    "/atlas-ui",
  );

  it.each([
    ["/atlas-ui/knowledge/a1", "/atlas-ui/knowledge/_.html"],
    ["/atlas-ui/knowledge/a1.txt", "/atlas-ui/knowledge/_.txt"],
    ["/atlas-ui/knowledge/a1/documents/b2", "/atlas-ui/knowledge/_/documents/_.html"],
    ["/atlas-ui/knowledge/sets/s1", "/atlas-ui/knowledge/sets/_.html"],
    ["/atlas-ui/knowledge/sets/s1.txt", "/atlas-ui/knowledge/sets/_.txt"],
  ])("%s → %s", (uri, file) => expect(find(lines, uri)).toBe(file));

  it.each(["/atlas-ui/knowledge", "/atlas-ui/knowledge/a1/b2", "/atlas-ui/knowledge/a1/documents", "/uc-ui/knowledge/a1"])(
    "%s 不归占位页管",
    (uri) => expect(find(lines, uri)).toBeUndefined(),
  );

  it("写死的排在编号前面", () => {
    expect(find(placeholderPages(["m/_/_.html", "m/new/_.html"], "/x-ui"), "/x-ui/m/new/1")).toBe("/x-ui/m/new/_.html");
  });
});

it("一打开就跳走的页面由服务器跳", () => {
  const page = (to: string) => `5:E{"digest":"NEXT_REDIRECT;replace;${to};307;"}\n7:null`;
  const data = { "index.txt": page("/keys"), "chat.txt": page("/"), "a/new.txt": page("/a?create=1"), "keys.txt": "1:null" };
  expect(redirects(data, "/kms-ui")).toEqual([
    '/kms-ui "/kms-ui/keys";',
    '/kms-ui/chat "/kms-ui";',
    '/kms-ui/a/new "/kms-ui/a?create=1";',
  ]);
});

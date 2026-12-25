import { cpSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const PLACEHOLDER = "_";
/** @param {string} text */
const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** @param {string[]} files @param {string} prefix */
export function placeholderPages(files, prefix) {
  const pages = files
    .filter((file) => file.endsWith(".html"))
    .map((file) => file.slice(0, -".html".length).split("/"))
    .filter((parts) => parts.includes(PLACEHOLDER))
    .sort((a, b) => (order(a) < order(b) ? -1 : 1));
  return pages.flatMap((parts) => {
    const pattern = parts.map((part) => (part === PLACEHOLDER ? "[^/]+" : escape(part))).join("/");
    const file = `${prefix}/${parts.join("/")}`;
    return [
      `"~^${escape(prefix)}/${pattern}\\.txt$" ${file}.txt;`,
      `"~^${escape(prefix)}/${pattern}$" ${file}.html;`,
    ];
  });
}

/** @param {string[]} parts */
const order = (parts) => parts.map((part) => (part === PLACEHOLDER ? "\uffff" : part)).join("/");

/** @param {Record<string, string>} data @param {string} prefix */
export function redirects(data, prefix) {
  return Object.entries(data).flatMap(([file, text]) => {
    const to = /"digest":"NEXT_REDIRECT;(?:replace|push);(\/[^;"\s]*);30\d;"/.exec(text)?.[1];
    if (!to) return [];
    const page = file.slice(0, -".txt".length);
    const from = page === "index" ? prefix : `${prefix}/${page}`;
    return [`${from} "${prefix}${to === "/" ? "" : to}";`];
  });
}

/** @param {string} out @param {string} prefix @param {string} target */
function main(out, prefix, target) {
  const name = prefix.slice(1);
  const files = readdirSync(out, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => path.relative(out, path.join(entry.parentPath, entry.name)));
  const pages = files.filter((file) => !file.startsWith("_next/"));

  const site = path.join(target, "srv", name);
  mkdirSync(path.dirname(site), { recursive: true });
  cpSync(out, site, { recursive: true });
  for (const kind of ["html", "txt"]) renameSync(path.join(site, `index.${kind}`), `${site}.${kind}`);

  const data = Object.fromEntries(
    pages.filter((file) => file.endsWith(".txt")).map((file) => [file, readFileSync(path.join(out, file), "utf8")]),
  );
  const routes = { "pages.d": placeholderPages(pages, prefix), "redirects.d": redirects(data, prefix) };
  for (const [kind, lines] of Object.entries(routes)) {
    const folder = path.join(target, "etc/nginx", kind);
    mkdirSync(folder, { recursive: true });
    writeFileSync(path.join(folder, `${name}.conf`), lines.map((line) => `${line}\n`).join(""));
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [out, prefix, target] = process.argv.slice(2);
  if (!out || !prefix || !/^\/[a-z-]+$/.test(prefix) || !target) throw new Error("用法：layout.mjs <out 目录> </前缀> <放到哪>");
  main(out, prefix, target);
}

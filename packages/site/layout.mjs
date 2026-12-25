import { cpSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

/**
 * 站点构建完以后，把 out/ 摆成 Web 服务器要的样子（docker/site/Dockerfile 里跑）：
 *
 *     node packages/site/layout.mjs report/web/out /report-ui /site
 *
 *     /site/srv/report-ui/…                    页面和静态文件，位置就是地址
 *     /site/etc/nginx/pages.d/report-ui.conf      带编号的地址 → 占位页
 *     /site/etc/nginx/redirects.d/report-ui.conf  一打开就跳走的页面 → 跳到哪
 *
 * 后两样是 Nginx 的 map 里的几行（docker/pages/nginx.conf），从构建结果里推出来，不用手写：
 * 加一个页面，不用改服务器的配置。
 */

const PLACEHOLDER = "_";
/** @param {string} text */
const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * 带编号的地址 → 占位页。
 * @param {string[]} files out/ 里的文件，如 dashboards/_/edit.html
 * @param {string} prefix
 */
export function placeholderPages(files, prefix) {
  const pages = files
    .filter((file) => file.endsWith(".html"))
    .map((file) => file.slice(0, -".html".length).split("/"))
    .filter((parts) => parts.includes(PLACEHOLDER))
    // 写死的排在编号前面：/knowledge/sets/甲 先认成知识集，而不是知识库里的什么
    .sort((a, b) => (order(a) < order(b) ? -1 : 1));
  return pages.flatMap((parts) => {
    const pattern = parts.map((part) => (part === PLACEHOLDER ? "[^/]+" : escape(part))).join("/");
    const file = `${prefix}/${parts.join("/")}`;
    // .txt 是同一页的数据，站内跳转时取它；写在前面，否则「甲.txt」也会被当成编号
    return [
      `"~^${escape(prefix)}/${pattern}\\.txt$" ${file}.txt;`,
      `"~^${escape(prefix)}/${pattern}$" ${file}.html;`,
    ];
  });
}

/** @param {string[]} parts */
const order = (parts) => parts.map((part) => (part === PLACEHOLDER ? "\uffff" : part)).join("/");

/**
 * 页面里写了 redirect("/keys") 的：由服务器直接跳，不用等浏览器把脚本跑起来。
 * ★ 认的是 Next 自己的写法；升级以后认不出来也只是慢一点，浏览器里照样会跳。
 * @param {Record<string, string>} data 文件 → 页面数据（.txt）
 * @param {string} prefix
 */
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
  // 首页的地址是 /report-ui，不带斜杠：和别的页面一样，「地址.html」「地址.txt」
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

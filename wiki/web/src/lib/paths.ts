import type { WikiFile } from "./types";

export const baseOf = (path: string) => path.slice(path.lastIndexOf("/") + 1);
export const folderOf = (path: string) => path.slice(0, Math.max(0, path.lastIndexOf("/")));

export function extensionOf(path: string): string {
  const name = baseOf(path);
  const at = name.lastIndexOf(".");
  return at > 0 ? name.slice(at + 1).toLowerCase() : "";
}

export function stemOf(path: string): string {
  const name = baseOf(path);
  const extension = extensionOf(path);
  return extension ? name.slice(0, -extension.length - 1) : name;
}

const SCHEME = /^([a-z][a-z0-9+.-]*:|\/\/)/i;

export type LinkTarget = { kind: "outside" } | { kind: "anchor"; id: string } | { kind: "file"; path: string; id: string };

function decoded(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

export function resolveLink(from: string, href: string): LinkTarget {
  if (SCHEME.test(href)) return { kind: "outside" };
  const [, target = "", id = ""] = /^([^#?]*)(?:\?[^#]*)?(?:#(.*))?$/s.exec(href) ?? [];
  if (!target) return { kind: "anchor", id: decoded(id) };
  const path = decoded(target);
  const parts = path.startsWith("/") ? [] : folderOf(from).split("/").filter(Boolean);
  for (const part of path.split("/")) {
    if (part === "..") parts.pop();
    else if (part && part !== ".") parts.push(part);
  }
  return { kind: "file", path: parts.join("/"), id: decoded(id) };
}

export interface Folder {
  path: string;
  name: string;
  folders: Folder[];
  files: WikiFile[];
}

export function folderTree(files: readonly WikiFile[]): Folder {
  const root: Folder = { path: "", name: "", folders: [], files: [] };
  const known = new Map([["", root]]);
  const at = (path: string): Folder => {
    const found = known.get(path);
    if (found) return found;
    const made: Folder = { path, name: baseOf(path), folders: [], files: [] };
    known.set(path, made);
    at(folderOf(path)).folders.push(made);
    return made;
  };
  for (const file of files) at(folderOf(file.path)).files.push(file);
  return root;
}

export function allFolders(files: readonly WikiFile[]): string[] {
  const found = new Set<string>();
  for (const { path } of files) for (let at = folderOf(path); at; at = folderOf(at)) found.add(at);
  return [...found].sort((a, b) => a.localeCompare(b, "zh-CN", { numeric: true }));
}

export function fileHref(project: string, path?: string | null, commit?: string): string {
  const query = new URLSearchParams();
  if (path) query.set("path", path);
  if (commit) query.set("commit", commit);
  const search = query.toString();
  return `/projects/${project}${search ? `?${search}` : ""}`;
}

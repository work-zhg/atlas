import type { paths } from "@atlas/api-types/wiki";
import { baseOf, folderOf, typedHttp, webClient, type ChatRef } from "@atlas/web-core";

import type { ReferenceSource } from "./source";

const API_BASE = `${process.env.NEXT_PUBLIC_WIKI_API_BASE ?? "/wiki"}/v1`;
const UI_BASE = process.env.NEXT_PUBLIC_WIKI_UI_BASE ?? "/wiki-ui";
const PROJECTS = 50;
const FOUND = 30;

const http = typedHttp<paths, "/v1">(webClient(API_BASE));

function link(project: string, path?: string, commit?: string): string {
  const query = new URLSearchParams();
  if (path) query.set("path", path);
  if (commit) query.set("commit", commit);
  const search = query.toString();
  return `${UI_BASE}/projects/${project}${search ? `?${search}` : ""}`;
}

function refOf({ id, name }: { id: string; name: string }, path = ""): ChatRef {
  if (!path) return { system: "wiki", item: id, name, href: link(id) };
  const at = path.replace(/\/$/, "");
  const place = [name, folderOf(at)].filter(Boolean).join(" / ");
  return { system: "wiki", item: `${id}/${path}`, name: baseOf(at), place, href: link(id, path) };
}

export const wikiSource: ReferenceSource = {
  system: "wiki",
  name: "Wiki",
  icon: "book",
  skill: "wiki",
  home: UI_BASE,
  projects: async ({ ids, offset, actsAs, signal }) => {
    const query = { ids, agent_uid: actsAs, offset, limit: ids?.length ?? PROJECTS };
    const { items, total } = await http.get("/projects", query, signal);
    return { items: items.map(({ id, name, editable, visibility }) => ({ id, name, editable, closed: visibility === "private" })), total };
  },
  files: (project, signal) => http.get(`/projects/${project}/tree`, undefined, signal),
  search: async ({ text, offset, actsAs, signal }) => {
    const { items, ...found } = await http.get("/search", { q: text, agent_uid: actsAs, offset, limit: FOUND }, signal);
    return { ...found, files: items.map((f) => ({ path: f.path, kind: f.kind, snippet: f.snippet, project: { id: f.project_id, name: f.project_name } })) };
  },
  changes: (thread, signal) => http.get(`/conversations/${thread}/changes`, undefined, signal),
  revert: (project, commit) => http.post(`/projects/${project}/commits/${commit}/revert`),
  refOf,
  link,
};

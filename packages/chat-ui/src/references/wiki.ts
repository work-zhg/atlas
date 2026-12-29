import type { paths } from "@atlas/api-types/wiki";
import type { IconName } from "@atlas/ui";
import { typedHttp, webClient, type ChatRef } from "@atlas/web-core";

import type { ReferenceOption, ReferenceQuery, ReferenceSource } from "./source";

const API_BASE = `${process.env.NEXT_PUBLIC_WIKI_API_BASE ?? "/wiki"}/v1`;
const UI_BASE = process.env.NEXT_PUBLIC_WIKI_UI_BASE ?? "/wiki-ui";
const FOUND = 30;
const LISTED = 200;

const http = typedHttp<paths, "/v1">(webClient(API_BASE));

interface ProjectLike {
  id: string;
  name: string;
}

const nameOf = (path: string) => path.slice(path.lastIndexOf("/") + 1);
const folderOf = (path: string) => path.slice(0, Math.max(0, path.lastIndexOf("/")));
const iconOf = (kind: string): IconName => (kind === "image" ? "image" : kind === "text" ? "code" : "file");

function pageOf(project: string, path?: string): string {
  return `${UI_BASE}/projects/${project}${path ? `?${new URLSearchParams({ path }).toString()}` : ""}`;
}

export function projectRef({ id, name }: ProjectLike): ChatRef {
  return { system: "wiki", item: id, name, href: pageOf(id) };
}

export function fileRef(project: ProjectLike, path: string): ChatRef {
  const place = [project.name, folderOf(path)].filter(Boolean).join(" / ");
  return { system: "wiki", item: `${project.id}/${path}`, name: nameOf(path), place, href: pageOf(project.id, path) };
}

function fileOption(project: ProjectLike, path: string, kind: string, hint: string): ReferenceOption {
  const ref = fileRef(project, path);
  return { ref, icon: iconOf(kind), label: ref.name, hint };
}

async function filesIn(inside: ChatRef, signal?: AbortSignal): Promise<ReferenceOption[]> {
  const tree = await http.get(`/projects/${inside.item}/tree`, undefined, signal);
  const project = { id: inside.item, name: inside.name };
  return [
    { ref: inside, icon: "book", label: "整个项目", hint: `${tree.files.length} 个文件` },
    ...tree.files.slice(0, LISTED).map((f) => fileOption(project, f.path, f.kind, folderOf(f.path))),
  ];
}

async function search({ text, inside, actsAs, signal }: ReferenceQuery): Promise<ReferenceOption[]> {
  if (inside && !text) return filesIn(inside, signal);
  const listing = !text;
  const query = { q: text, project_id: inside?.item, agent_uid: actsAs, limit: FOUND };
  const found = await http.get("/search", query, signal);
  return [
    ...found.projects.map((p): ReferenceOption => ({ ref: projectRef(p), icon: "book", label: p.name, hint: listing ? (p.editable ? undefined : "只读") : "整个项目", opens: listing })),
    ...found.items.map((f) => {
      const project = { id: f.project_id, name: f.project_name };
      return fileOption(project, f.path, f.kind, inside ? folderOf(f.path) : (fileRef(project, f.path).place ?? ""));
    }),
  ];
}

export const wikiSource: ReferenceSource = {
  system: "wiki",
  name: "Wiki",
  icon: "book",
  skill: "wiki",
  prompt: (inside) => (inside ? "搜索文件" : "搜索项目、文件"),
  empty: "暂无 Wiki 项目",
  search,
};

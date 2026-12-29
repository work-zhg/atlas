import type { ConversationChangeOut, ConversationChangesOut } from "@atlas/api-types/wiki";
import type { FileKind, IconName } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";

import { wikiSource } from "./wiki";

export type { ChangedFile } from "@atlas/api-types/wiki";
export type Change = ConversationChangeOut;
export type Changes = ConversationChangesOut;

export interface SourceProject {
  id: string;
  name: string;
  editable: boolean;
  closed?: boolean;
}

export interface SourceFile {
  path: string;
  kind: FileKind;
}

export interface SourceFiles {
  home: string | null;
  files: SourceFile[];
}

export interface Found {
  projects: SourceProject[];
  files: (SourceFile & { project: Pick<SourceProject, "id" | "name">; snippet: string })[];
  total: number;
  indexing: boolean;
}

interface Ask {
  offset?: number;
  actsAs?: string;
  signal?: AbortSignal;
}

export interface ReferenceSource {
  system: string;
  name: string;
  icon: IconName;
  skill: string;
  home: string;
  projects: (ask: Ask & { ids?: string[] }) => Promise<{ items: SourceProject[]; total: number }>;
  files: (project: string, signal?: AbortSignal) => Promise<SourceFiles>;
  search: (ask: Ask & { text: string }) => Promise<Found>;
  changes: (thread: string, signal?: AbortSignal) => Promise<Changes>;
  revert: (project: string, commit: string) => Promise<unknown>;
  refOf: (project: Pick<SourceProject, "id" | "name">, path?: string) => ChatRef;
  link: (project: string, path?: string, commit?: string) => string;
}

const SOURCES: ReferenceSource[] = [wikiSource];

export function sourcesFor(skills: readonly string[]): ReferenceSource[] {
  return SOURCES.filter((s) => skills.includes(s.skill));
}

export function sourceOf(system: string): ReferenceSource | undefined {
  return SOURCES.find((s) => s.system === system);
}

export function localPage(href: string): string | null {
  if (typeof window === "undefined") return null;
  const { origin, pathname, search, hash } = new URL(href, window.location.href);
  const inside = origin === window.location.origin && SOURCES.some((s) => pathname === s.home || pathname.startsWith(`${s.home}/`));
  return inside ? pathname + search + hash : null;
}

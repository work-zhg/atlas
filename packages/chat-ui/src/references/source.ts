import type { IconName } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";

import { wikiSource } from "./wiki";

export interface ReferenceOption {
  ref: ChatRef;
  icon: IconName;
  label: string;
  hint?: string;
  opens?: boolean;
}

export interface ReferenceQuery {
  text: string;
  inside?: ChatRef;
  actsAs?: string;
  signal?: AbortSignal;
}

export interface ReferenceSource {
  system: string;
  name: string;
  icon: IconName;
  skill: string;
  prompt: (inside: boolean) => string;
  empty: string;
  search: (query: ReferenceQuery) => Promise<ReferenceOption[]>;
}

const SOURCES: ReferenceSource[] = [wikiSource];

export function sourcesFor(skills: readonly string[]): ReferenceSource[] {
  return SOURCES.filter((s) => skills.includes(s.skill));
}

export function sourceOf(system: string): ReferenceSource | undefined {
  return SOURCES.find((s) => s.system === system);
}

export function sameRef(a: ChatRef, b: ChatRef): boolean {
  return a.system === b.system && a.item === b.item && a.quote === b.quote;
}

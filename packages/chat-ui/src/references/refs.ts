import type { ChatRef } from "@atlas/web-core";

export type Held = "itself" | "above" | null;

export function sameRef(a: ChatRef, b: ChatRef): boolean {
  return a.system === b.system && a.item === b.item && a.quote === b.quote;
}

function covers(upper: string, item: string): boolean {
  if (upper === item) return true;
  if (upper.endsWith("/")) return item.startsWith(upper);
  return !upper.includes("/") && item.startsWith(`${upper}/`);
}

const wholes = (refs: readonly ChatRef[], system: string) => refs.filter((r) => r.system === system && !r.quote);

export function heldAs(refs: readonly ChatRef[], { system, item }: ChatRef): Held {
  const holder = wholes(refs, system).find((r) => covers(r.item, item));
  if (!holder) return null;
  return holder.item === item ? "itself" : "above";
}

export function withRef(refs: ChatRef[], ref: ChatRef): ChatRef[] {
  if (ref.quote) return refs.some((r) => sameRef(r, ref)) ? refs : [...refs, ref];
  if (heldAs(refs, ref)) return refs;
  const inside = wholes(refs, ref.system).filter((r) => covers(ref.item, r.item));
  return [...refs.filter((r) => !inside.includes(r)), ref];
}

export function projectOf({ item }: ChatRef): string {
  return item.split("/", 1)[0]!;
}

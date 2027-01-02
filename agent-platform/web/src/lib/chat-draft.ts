import { chatDraftUrl } from "@atlas/web-core";

export function askHref(text?: string, agent?: string): string {
  const { hash } = new URL(chatDraftUrl({ refs: [], text }), "http://atlas");
  return `/${agent ? `?agent=${agent}` : ""}${hash}`;
}

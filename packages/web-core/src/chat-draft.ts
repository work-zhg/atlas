export interface ChatRef {
  system: string;
  item: string;
  name: string;
  place?: string;
  href?: string;
  quote?: string;
}

export interface ChatDraft {
  refs: ChatRef[];
  text?: string;
}

export const MAX_REFS = 10;
export const MAX_QUOTE = 2000;

const AGENT_UI_BASE = (process.env.NEXT_PUBLIC_AGENT_UI_BASE ?? "/atlas-ui").replace(/\/+$/, "");
const KEY = "draft";

export function chatDraftUrl(draft: ChatDraft): string {
  const refs = draft.refs.slice(0, MAX_REFS).map((r) => ({ ...r, quote: r.quote?.slice(0, MAX_QUOTE) }));
  return `${AGENT_UI_BASE}/#${KEY}=${encodeURIComponent(JSON.stringify({ ...draft, refs }))}`;
}

const textOf = (value: unknown) => (typeof value === "string" && value ? value : undefined);

function refOf(value: unknown): ChatRef[] {
  const r = (value ?? {}) as Partial<Record<keyof ChatRef, unknown>>;
  const [system, item, name, href] = [r.system, r.item, r.name, r.href].map(textOf);
  if (!system || !item || !name) return [];
  const local = href && /^\/(?![/\\])/.test(href) ? href : undefined;
  return [{ system, item, name, place: textOf(r.place), href: local, quote: textOf(r.quote)?.slice(0, MAX_QUOTE) }];
}

export function readChatDraft(hash: string): ChatDraft | null {
  const raw = new URLSearchParams(hash.replace(/^#/, "")).get(KEY);
  if (!raw) return null;
  try {
    const { refs, text } = JSON.parse(raw) as Partial<ChatDraft>;
    if (!Array.isArray(refs)) return null;
    return { refs: refs.flatMap(refOf).slice(0, MAX_REFS), text: textOf(text) };
  } catch {
    return null;
  }
}

import { chatDraftUrl, parseRef, type ChatRef } from "./chat-draft";

export const CHAT_PARAM = "chat";
export const NEW_CHAT = "new-";

const CHANNEL = "atlas:chat-refs";
const ANSWER_MS = 1000;
const KEPT = "atlas:from-chat";
const BEGAN = "atlas:chat-began:";

export type RefResult = "added" | "full" | "closed";

interface Offer {
  type: "offer";
  id: string;
  chat: string;
  ref: ChatRef;
}

interface Answer {
  type: "answer";
  id: string;
  result: RefResult;
}

export function withChat(href: string, chat: string): string {
  const [page = "", hash] = href.split("#", 2);
  const [path = "", search] = page.split("?", 2);
  const query = new URLSearchParams(search);
  query.set(CHAT_PARAM, chat);
  return `${path}?${query.toString()}${hash === undefined ? "" : `#${hash}`}`;
}

export function chatUrl(chat: string, ref?: ChatRef): string {
  const refs = ref ? [ref] : [];
  return chatDraftUrl({ refs }, chat.startsWith(NEW_CHAT) ? "" : `chat/${chat}`);
}

export function sendToChat(chat: string, ref: ChatRef): Promise<RefResult> {
  if (typeof BroadcastChannel === "undefined") return Promise.resolve("closed");
  const channel = new BroadcastChannel(CHANNEL);
  const id = `${Date.now()}-${Math.random()}`;
  return new Promise<RefResult>((resolve) => {
    const finish = (result: RefResult) => {
      clearTimeout(waiting);
      channel.close();
      resolve(result);
    };
    const waiting = setTimeout(() => finish("closed"), ANSWER_MS);
    channel.onmessage = ({ data }: MessageEvent<Offer | Answer>) => {
      if (data.type === "answer" && data.id === id) finish(data.result);
    };
    channel.postMessage({ type: "offer", id, chat, ref } satisfies Offer);
  });
}

function kept(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function keep(key: string, value: string | null): void {
  try {
    if (value === null) window.sessionStorage.removeItem(key);
    else window.sessionStorage.setItem(key, value);
  } catch {
    return;
  }
}

export function chatBegan(asNew: string, thread: string): void {
  keep(BEGAN + thread, asNew);
}

export function listenForRefs(chat: string, onRef: (ref: ChatRef) => boolean): () => void {
  if (typeof BroadcastChannel === "undefined") return () => undefined;
  const mine = [chat, kept(BEGAN + chat)];
  const channel = new BroadcastChannel(CHANNEL);
  channel.onmessage = ({ data }: MessageEvent<Offer | Answer>) => {
    if (data.type !== "offer" || !mine.includes(data.chat)) return;
    const ref = parseRef(data.ref);
    if (ref) channel.postMessage({ type: "answer", id: data.id, result: onRef(ref) ? "added" : "full" } satisfies Answer);
  };
  return () => channel.close();
}

export function takeFromChat(): string | null {
  const url = new URL(window.location.href);
  const asked = url.searchParams.get(CHAT_PARAM);
  if (asked) {
    keep(KEPT, asked);
    url.searchParams.delete(CHAT_PARAM);
    window.history.replaceState(null, "", url);
    return asked;
  }
  const [arrived] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  if (arrived?.type === "navigate") keep(KEPT, null);
  return kept(KEPT);
}

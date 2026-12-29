import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { readChatDraft, type ChatRef } from "./chat-draft";
import { chatBegan, chatUrl, listenForRefs, sendToChat, takeFromChat, withChat } from "./chat-link";

const ref: ChatRef = { system: "wiki", item: "p1/a.md", name: "a.md", href: "/wiki-ui/projects/p1?path=a.md", quote: "第一段" };

const session = (saved = new Map<string, string>()) => ({
  getItem: (k: string) => saved.get(k) ?? null,
  setItem: (k: string, v: string) => saved.set(k, v),
  removeItem: (k: string) => saved.delete(k),
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("引用回原来的对话", () => {
  let stop: () => void = () => undefined;
  afterEach(() => stop());

  it("开着这段对话的页面收到，别的对话收不到", async () => {
    const here = vi.fn((_: ChatRef) => true);
    const other = vi.fn((_: ChatRef) => true);
    const ends = [listenForRefs("t1", here), listenForRefs("t2", other)];
    stop = () => ends.forEach((end) => end());
    expect(await sendToChat("t1", ref)).toBe("added");
    expect(here).toHaveBeenCalledWith(expect.objectContaining(ref));
    expect(other).not.toHaveBeenCalled();
  });

  it("从新对话打开的页面，发出第一条消息以后还是引用到这段对话", async () => {
    vi.stubGlobal("window", { sessionStorage: session() });
    chatBegan("new-1", "t1");
    stop = listenForRefs("t1", () => true);
    expect(await sendToChat("new-1", ref)).toBe("added");
  });

  it("对话那边放不下了，要说出来", async () => {
    stop = listenForRefs("t1", () => false);
    expect(await sendToChat("t1", ref)).toBe("full");
  });

  it("对话的页面已经关了", async () => {
    expect(await sendToChat("t1", ref)).toBe("closed");
  });

  it("关了以后重新打开这段对话，引用还在", () => {
    const reopened = chatUrl("t1", ref);
    expect(reopened).toMatch(/^\/atlas-ui\/chat\/t1#draft=/);
    expect(readChatDraft(new URL(reopened, "https://example.com").hash)?.refs).toEqual([ref]);
    expect(chatUrl("new-1", ref)).toMatch(/^\/atlas-ui\/#draft=/);
    expect(chatUrl("t1")).toBe("/atlas-ui/chat/t1");
  });

  it("地址上原有的参数和锚点不变", () => {
    expect(withChat("/wiki-ui/projects/p1", "t1")).toBe("/wiki-ui/projects/p1?chat=t1");
    expect(withChat("/wiki-ui/projects/p1?path=a%26b.md&chat=old#第二节", "t1")).toBe("/wiki-ui/projects/p1?path=a%26b.md&chat=t1#第二节");
  });
});

describe("从哪段对话打开的", () => {
  const kept = new Map<string, string>();
  let arrived = "navigate";
  const visit = (href: string, type = "navigate") => {
    arrived = type;
    vi.stubGlobal("window", {
      location: { href },
      history: { state: null, replaceState: vi.fn() },
      sessionStorage: session(kept),
    });
    return takeFromChat();
  };
  beforeEach(() => {
    kept.clear();
    vi.spyOn(performance, "getEntriesByType").mockImplementation(() => [{ type: arrived }] as unknown as PerformanceEntryList);
  });

  it("记下来，并从地址里去掉，复制链接时不带着它", () => {
    expect(visit("https://example.com/wiki-ui/projects/p1?path=a.md&chat=t1")).toBe("t1");
    const [, , url] = vi.mocked(window.history.replaceState).mock.calls[0]!;
    expect(String(url)).toBe("https://example.com/wiki-ui/projects/p1?path=a.md");
  });

  it("刷新还记得，在同一个标签页重新打开别的地址就不算了", () => {
    visit("https://example.com/wiki-ui/projects/p1?chat=t1");
    expect(visit("https://example.com/wiki-ui/projects/p1", "reload")).toBe("t1");
    expect(visit("https://example.com/wiki-ui/projects/p2")).toBeNull();
    expect(visit("https://example.com/wiki-ui/projects/p2", "reload")).toBeNull();
  });
});

"use client";


import { usePathParams } from "@atlas/site";
import { BrowserPage } from "@/features/chat/BrowserPage";

/** /browser/<threadId> —— 会话浏览器的实时画面，从对话头部的「浏览器」新标签打开 */
export default function BrowserRoute() {
  const { threadId } = usePathParams("/browser/[threadId]");
  return <BrowserPage threadId={threadId} />;
}

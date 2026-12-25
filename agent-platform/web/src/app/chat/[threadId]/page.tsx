"use client";

import { usePathParams } from "@atlas/site";

import { ChatWorkbench } from "@/features/chat/ChatWorkbench";

/** 会话 URL 可直接分享 / 收藏，浏览器前进后退也符合直觉。 */
export default function ChatPage() {
  return <ChatWorkbench threadId={usePathParams("/chat/[threadId]").threadId} />;
}

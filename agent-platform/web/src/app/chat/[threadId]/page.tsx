"use client";

import { usePathParams } from "@atlas/site";

import { ChatWorkbench } from "@/features/chat/ChatWorkbench";

export default function ChatPage() {
  return <ChatWorkbench threadId={usePathParams("/chat/[threadId]").threadId} />;
}

"use client";


import { usePathParams } from "@atlas/site";
import { BrowserPage } from "@/features/chat/BrowserPage";

export default function BrowserRoute() {
  const { threadId } = usePathParams("/browser/[threadId]");
  return <BrowserPage threadId={threadId} />;
}

"use client";


import { usePathParams } from "@atlas/site";
import { SetPage } from "@/features/knowledge/SetPage";

export default function Page() {
  const { setId } = usePathParams("/knowledge/sets/[setId]");
  return <SetPage setId={setId} />;
}

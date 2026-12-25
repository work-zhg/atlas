"use client";


import { usePathParams } from "@atlas/site";
import { AgentStudio } from "@/features/editor/AgentStudio";

export default function AgentEditorPage() {
  const { agentId } = usePathParams("/agents/[agentId]");
  return <AgentStudio agentId={agentId} />;
}

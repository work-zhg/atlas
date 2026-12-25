"use client";


import { usePathParams } from "@atlas/site";
import { AgentStudio } from "@/features/editor/AgentStudio";

/** 编辑智能体：左边配置、右边调试预览 */
export default function AgentEditorPage() {
  const { agentId } = usePathParams("/agents/[agentId]");
  return <AgentStudio agentId={agentId} />;
}

"use client";


import { usePathParams } from "@atlas/site";
import { CredentialsPage } from "@/features/credentials/CredentialsPage";

export default function Page() {
  const { agentId } = usePathParams("/credentials/agents/[agentId]");
  return <CredentialsPage key={agentId} owner={`agent:${agentId}`} />;
}

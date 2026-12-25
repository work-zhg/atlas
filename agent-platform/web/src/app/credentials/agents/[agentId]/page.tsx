"use client";


import { usePathParams } from "@atlas/site";
import { CredentialsPage } from "@/features/credentials/CredentialsPage";

/** 凭据管理 › 数字员工：以智能体自己的身份运行时，所有使用者共用它的凭据；只有所有者能管 */
export default function Page() {
  const { agentId } = usePathParams("/credentials/agents/[agentId]");
  return <CredentialsPage key={agentId} owner={`agent:${agentId}`} />;
}

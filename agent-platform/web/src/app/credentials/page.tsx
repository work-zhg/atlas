"use client";

import { CredentialsPage } from "@/features/credentials/CredentialsPage";

/** 凭据管理 › 我的凭据：以我的身份运行的智能体用这些 */
export default function Page() {
  return <CredentialsPage owner="me" />;
}

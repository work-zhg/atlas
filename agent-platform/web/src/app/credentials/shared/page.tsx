"use client";

import { CredentialsPage } from "@/features/credentials/CredentialsPage";

/** 凭据管理 › 共享凭据：租户的，所有智能体都能用（数字员工可以不用）；管理员能改 */
export default function Page() {
  return <CredentialsPage owner="shared" />;
}

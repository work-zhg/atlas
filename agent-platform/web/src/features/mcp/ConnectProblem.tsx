"use client";

import { ErrorBox } from "@atlas/ui";

import { Notice } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { connectDetails } from "./address";

export function ConnectProblem({ error }: { error: Error | null }) {
  if (!error) return null;
  const details = connectDetails(error);
  if (!details) return <ErrorBox error={error} />;
  const asking = details.problem === "login_required";
  return (
    <Notice tone={asking ? "good" : "stop"} title={asking ? t("connect.needsCredential") : error.message}>
      {details.hint}
    </Notice>
  );
}

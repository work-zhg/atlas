"use client";

import { usePathParams } from "@atlas/site";
import { ErrorBox, PageHead } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Result, Spin } from "antd";
import { useCallback, useRef } from "react";

import { RuleEditor } from "@/components/RuleEditor";
import { t } from "@/i18n";
import { useRule } from "@/lib/hooks";

export default function RulePage() {
  const { id } = usePathParams("/rules/[id]");
  const editing = useRef<number | null>(null);
  const { data: rule, error, isLoadingError, refetch } = useRule(id, () => editing.current);
  const revision = rule?.revision ?? null;
  const mark = useCallback(
    (dirty: boolean) => {
      editing.current = dirty ? revision : null;
    },
    [revision],
  );

  if (error instanceof ApiError && error.status === 404) {
    return (
      <>
        <PageHead back="/rules" title={t("rule.list")} />
        <Result status="404" title={t("rule.gone")} />
      </>
    );
  }
  if (isLoadingError) {
    return (
      <>
        <PageHead back="/rules" title={t("rule.list")} />
        <ErrorBox error={error} onRetry={() => void refetch()} />
      </>
    );
  }
  if (!rule) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <RuleEditor key={rule.revision} rule={rule} start={{ engine: rule.engine, definition: rule.definition }} onDirty={mark} />;
}

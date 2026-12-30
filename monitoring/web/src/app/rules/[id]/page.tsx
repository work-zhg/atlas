"use client";

import { usePathParams } from "@atlas/site";
import { ErrorBox, PageHead } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Result, Spin } from "antd";
import { useRef } from "react";

import { RuleEditor } from "@/components/RuleEditor";
import { t } from "@/i18n";
import { useCatalog, useRule } from "@/lib/hooks";

export default function RulePage() {
  const { id } = usePathParams("/rules/[id]");
  const editing = useRef<number | null>(null);
  const rule = useRule(id, () => editing.current);
  const catalog = useCatalog();
  const failed = rule.isLoadingError ? rule : catalog.isLoadingError ? catalog : null;

  if (rule.error instanceof ApiError && rule.error.status === 404) {
    return (
      <>
        <PageHead back="/rules" title={t("rule.list")} />
        <Result status="404" title={t("rule.gone")} />
      </>
    );
  }
  if (failed) {
    return (
      <>
        <PageHead back="/rules" title={t("rule.list")} />
        <ErrorBox error={failed.error} onRetry={() => void failed.refetch()} />
      </>
    );
  }
  if (!rule.data || !catalog.data) return <Spin style={{ display: "block", marginTop: 120 }} />;
  const { revision } = rule.data;
  return <RuleEditor key={revision} rule={rule.data} catalog={catalog.data} onDirty={(dirty) => (editing.current = dirty ? revision : null)} />;
}

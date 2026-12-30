"use client";

import { ErrorBox, PageHead } from "@atlas/ui";
import { Result, Spin } from "antd";

import { RuleEditor } from "@/components/RuleEditor";
import { t } from "@/i18n";
import { useCatalog, useMe } from "@/lib/hooks";

export default function NewRulePage() {
  const { data: me } = useMe();
  const { data: catalog, error, isLoadingError, refetch } = useCatalog();
  const manages = me?.categories.some((c) => c.manage);
  if (isLoadingError || (me && !manages)) {
    return (
      <>
        <PageHead back="/rules" title={t("rule.new")} />
        {isLoadingError ? <ErrorBox error={error} onRetry={() => void refetch()} /> : <Result status="403" title={t("common.noEditAccess")} />}
      </>
    );
  }
  if (!catalog || !me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <RuleEditor rule={null} catalog={catalog} />;
}

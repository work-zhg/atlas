"use client";

import { Button } from "antd";
import Link from "next/link";
import { useState } from "react";

import type { GwServiceDetail } from "@/api/mcp-gateway";
import { Notice } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { useTested } from "./descriptions";
import { SuggestionCards } from "./SuggestionCards";

export function DescriptionStrip({ service }: { service: GwServiceDetail }) {
  const tested = useTested(service);
  const [open, setOpen] = useState(false);
  const { all, weak, testing, problem } = tested;
  const draft = service.status === "draft";

  if (tested.error || problem)
    return (
      <Notice tone="warn" title={t("mcp.notTested")} action={<Button onClick={tested.retry}>{t("common.retry")}</Button>}>
        {problem?.message ?? tested.error?.message}
      </Notice>
    );
  if (all.length === 0 && !tested.loading) return null;
  if (testing > 0 || all.length === 0)
    return (
      <Notice
        tone="plain"
        busy
        title={all.length > 0 ? t("description.testingCount", { done: all.length - testing, total: all.length }) : t("description.testing")}
      >
        {draft ? t("mcp.testingDraft") : t("mcp.testingLeave")}
      </Notice>
    );
  return (
    <>
      {weak.length > 0 ? (
        <Notice
          tone="warn"
          title={t("mcp.weakFound", { count: weak.length })}
          action={
            <>
              {draft ? (
                <Button onClick={() => setOpen(!open)}>{open ? t("common.collapse") : t("mcp.viewEach")}</Button>
              ) : (
                <Link href={`/mcp/improve/${service.name}`}>
                  <Button>{t("mcp.viewEach")}</Button>
                </Link>
              )}
              <Button type="primary" ghost loading={tested.adoptAll.busy} onClick={tested.adoptAll.run}>
                {t("mcp.adoptCount", { count: weak.length })}
              </Button>
            </>
          }
        >
          {draft ? t("mcp.weakDraft") : t("mcp.weakLive")}
        </Notice>
      ) : (
        <Notice tone="good" title={t("mcp.allClear")} />
      )}
      {open && <SuggestionCards service={service} tested={tested} />}
    </>
  );
}

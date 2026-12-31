"use client";

import type { Engine, ViewOut } from "@atlas/api-types/monitoring";
import { ErrorBox, PageHead } from "@atlas/ui";
import { useViews } from "@atlas/views-ui";
import { Result, Spin } from "antd";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { RuleEditor } from "@/components/RuleEditor";
import { t } from "@/i18n";
import { ENDPOINT } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { useRoom } from "@/lib/room";
import { blank, startSql } from "@/lib/rule";
import { samplesFor } from "@/lib/samples";

function startFrom(views: ViewOut[], wanted: string | null) {
  const readable = views.filter((v) => v.readable);
  const view = readable.find((v) => v.name === wanted) ?? readable.find((v) => v.kind === "platform") ?? readable[0];
  return (engine: Engine) => blank(engine, engine === "sql" ? (view ? startSql(view) : "") : (samplesFor("promql", [])[0]?.query ?? ""));
}

function NewRule() {
  const wanted = useSearchParams().get("view");
  const { data: me } = useMe();
  const { data: views, error, isLoadingError, refetch } = useViews(ENDPOINT);
  const { denied } = useRoom(undefined);
  if (isLoadingError || denied) {
    return (
      <>
        <PageHead back="/rules" title={t("rule.new")} />
        {isLoadingError ? <ErrorBox error={error} onRetry={() => void refetch()} /> : <Result status="403" title={t("rule.noViews")} subTitle={denied} />}
      </>
    );
  }
  if (!views || !me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  const startOf = startFrom(views.data, wanted);
  const engine: Engine = views.data.some((v) => v.readable) ? "sql" : "promql";
  return <RuleEditor rule={null} start={{ engine, definition: startOf(engine) }} startOf={startOf} />;
}

export default function NewRulePage() {
  return (
    <Suspense>
      <NewRule />
    </Suspense>
  );
}

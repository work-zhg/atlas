"use client";

import { NotFoundPage } from "@atlas/ui";
import { Button } from "antd";
import Link from "next/link";

import { type GwServiceDetail, useGwService } from "@/api/mcp-gateway";
import { Flow, Notice, Waiting, Welcome } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { useTested } from "./descriptions";
import { SuggestionCards } from "./SuggestionCards";

export function ImprovePage({ name }: { name: string }) {
  const serviceQ = useGwService(name);
  const service = serviceQ.data;
  if (!service)
    return <Waiting title={t("description.improve")} back="/mcp" error={serviceQ.error} onRetry={() => void serviceQ.refetch()} />;
  return service.can_manage && !service.platform ? <Improve service={service} /> : <NotFoundPage />;
}

function Improve({ service }: { service: GwServiceDetail }) {
  const tested = useTested(service);
  const back = `/mcp/services/${service.name}`;
  const { weak, all, adoptAll } = tested;
  const title = t("description.improveOf", { name: service.display_name });
  if (tested.loading || (tested.error && all.length === 0))
    return <Waiting title={title} back={back} error={tested.error} onRetry={tested.retry} />;
  return (
    <Flow
      title={title}
      back={back}
      foot={
        <>
          <span>{weak.length > 0 ? t("mcp.adoptedAtOnce") : t("mcp.nothingToImprove")}</span>
          {weak.length > 0 ? (
            <Button type="primary" loading={adoptAll.busy} onClick={adoptAll.run}>
              {t("mcp.adoptAll", { count: weak.length })}
            </Button>
          ) : (
            <Link href={back}>
              <Button type="primary">{t("mcp.backToService")}</Button>
            </Link>
          )}
        </>
      }
    >
      {tested.testing > 0 && (
        <Notice tone="plain" busy title={t("description.testingCount", { done: all.length - tested.testing, total: all.length })} />
      )}
      {tested.problem && (
        <Notice tone="warn" title={t("mcp.notTested")} action={<Button onClick={tested.retry}>{t("common.retry")}</Button>}>
          {tested.problem.message}
        </Notice>
      )}
      {weak.length === 0 && tested.testing === 0 && !tested.problem && <Welcome title={t("mcp.allClear")} />}
      <SuggestionCards service={service} tested={tested} />
    </Flow>
  );
}

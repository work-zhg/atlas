"use client";

import { dateTime, systemName, useSystems } from "@atlas/ops-ui";
import { DataTable, ErrorBox, Icon, ListToolbar, PageHead, RowActions, usePaging } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
import { Alert, Button, Select } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { t } from "@/i18n";
import { BackfillForm } from "@/components/BackfillForm";
import { BackfillsDrawer } from "@/components/BackfillsDrawer";
import { BatchDrawer } from "@/components/BatchDrawer";
import { IssuesDrawer } from "@/components/IssuesDrawer";
import { SOURCE, TablesDrawer } from "@/components/TablesDrawer";
import { BatchTag, elapsed } from "@/components/tags";
import { useStopBackfill } from "@/components/useStopBackfill";
import { useCan } from "@/lib/api";
import { BATCH_KIND, type Batch, type BatchKind, useBatches, useOverview, useSources } from "@/lib/pipeline";

type Panel = "backfill" | "backfills" | "issues" | "tables" | "sources";

export default function Page() {
  return (
    <Suspense>
      <DataJobs />
    </Suspense>
  );
}

function DataJobs() {
  const can = useCan();
  const router = useRouter();
  const batch = useSearchParams().get("batch");
  const openBatch = (id: string | null) => router.replace(id ? `/runs?batch=${id}` : "/runs", { scroll: false });
  const [panel, setPanel] = useState<Panel | null>(null);
  const [kind, setKind] = useState<BatchKind>();
  const paging = usePaging(kind ?? "");
  const q = useBatches(kind, paging.page);
  const stop = useStopBackfill();
  const close = () => setPanel(null);

  return (
    <>
      <PageHead
        title={t("run.title")}
        extra={
          <>
            <Button onClick={() => setPanel("tables")}>{t("table.title")}</Button>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!can.write} title={can.hint} onClick={() => setPanel("backfill")}>
              {t("run.backfill")}
            </Button>
            <RowActions
              items={[
                { key: "backfills", label: t("backfill.title"), onClick: () => setPanel("backfills") },
                { key: "issues", label: t("issue.title"), onClick: () => setPanel("issues") },
              ]}
            />
          </>
        }
      />
      <Issues onSources={() => setPanel("sources")} />
      <ListToolbar>
        <Select
          allowClear
          aria-label={t("common.type")}
          placeholder={t("run.dailyAndBackfill")}
          style={{ width: 160 }}
          value={kind}
          onChange={setKind}
          options={(["daily", "backfill", "live"] as const).map((value) => ({ value, label: BATCH_KIND[value] }))}
        />
      </ListToolbar>
      <DataTable<Batch>
        rowKey="batch_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        onOpen={(b) => openBatch(b.batch_uuid)}
        empty={kind ? t("run.noMatch") : t("run.none")}
        columns={[
          { title: t("run.bizDate"), minWidth: 130, render: (_, b) => <b>{b.biz_date}</b> },
          { title: t("common.type"), width: 120, render: (_, b) => BATCH_KIND[b.kind] },
          { title: t("common.status"), width: 120, render: (_, b) => <BatchTag status={b.status} /> },
          { title: t("run.progress"), width: 110, align: "right", render: (_, b) => `${b.succeeded} / ${b.total}` },
          { title: t("run.startedAt"), width: 190, render: (_, b) => dateTime(b.opened_at) },
          { title: t("common.duration"), width: 140, align: "right", render: (_, b) => elapsed(b.opened_at, b.finished_at) },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, b) => (
              <RowActions
                items={[
                  { key: "view", label: t("common.view"), primary: true, onClick: () => openBatch(b.batch_uuid) },
                  b.backfill_uuid !== null &&
                    b.status === "running" && {
                      key: "stop",
                      label: t("common.stop"),
                      danger: true,
                      disabled: !can.write,
                      hint: can.hint,
                      onClick: () => stop(b.backfill_uuid!),
                    },
                ]}
              />
            ),
          },
        ]}
      />
      {panel === "backfill" && <BackfillForm onClose={close} />}
      {panel === "backfills" && <BackfillsDrawer onClose={close} />}
      {panel === "issues" && (
        <IssuesDrawer
          onClose={close}
          onOpenBatch={(id) => {
            close();
            openBatch(id);
          }}
        />
      )}
      {(panel === "tables" || panel === "sources") && <TablesDrawer initial={panel} onClose={close} />}
      {batch && <BatchDrawer id={batch} onClose={() => openBatch(null)} />}
    </>
  );
}

function Issues({ onSources }: { onSources: () => void }) {
  const overview = useOverview();
  const sources = useSources();
  const { data: systems } = useSystems();
  const late = overview.data?.topics.filter((t) => t.late) ?? [];
  const stopped = overview.data?.topics.filter((t) => t.live_behind) ?? [];
  const broken = sources.data?.data.filter((s) => s.status !== "ok") ?? [];
  return (
    <>
      <ErrorBox error={overview.error} onRetry={() => void overview.refetch()} />
      {late.map((one) => (
        <Alert
          key={one.code}
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("issue.late", { title: one.title, due: overview.data!.due, deadline: one.deadline })}
        />
      ))}
      {stopped.map((one) => (
        <Alert
          key={`${one.code}-live`}
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("issue.liveBehind", { title: one.title, time: dateTime(one.live_until) })}
        />
      ))}
      {broken.length > 0 && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={clauses(broken.map((s) => t("issue.source", { system: systemName(systems, s.code), status: SOURCE[s.status][0] })))}
          action={
            <Button size="small" onClick={onSources}>
              {t("common.view")}
            </Button>
          }
        />
      )}
    </>
  );
}

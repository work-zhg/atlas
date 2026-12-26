"use client";

import { dateTime, systemName, useSystems } from "@atlas/ops-ui";
import { DataTable, ErrorBox, Icon, ListToolbar, PageHead, RowActions, usePaging } from "@atlas/ui";
import { Alert, Button, Select } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { BackfillForm } from "@/components/BackfillForm";
import { BackfillsDrawer } from "@/components/BackfillsDrawer";
import { BatchDrawer } from "@/components/BatchDrawer";
import { IssuesDrawer } from "@/components/IssuesDrawer";
import { SOURCE, TablesDrawer } from "@/components/TablesDrawer";
import { BatchTag, elapsed } from "@/components/tags";
import { useStopBackfill } from "@/components/useStopBackfill";
import { useCan } from "@/lib/api";
import { type Batch, type BatchKind, useBatches, useOverview, useSources } from "@/lib/pipeline";

const KIND: Record<BatchKind, string> = { daily: "每日同步", backfill: "补数" };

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
        title="数据任务"
        extra={
          <>
            <Button onClick={() => setPanel("tables")}>数据表</Button>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!can.write} title={can.hint} onClick={() => setPanel("backfill")}>
              补数
            </Button>
            <RowActions
              items={[
                { key: "backfills", label: "补数记录", onClick: () => setPanel("backfills") },
                { key: "issues", label: "异常记录", onClick: () => setPanel("issues") },
              ]}
            />
          </>
        }
      />
      <Issues onSources={() => setPanel("sources")} />
      <ListToolbar>
        <Select
          allowClear
          aria-label="类型"
          placeholder="全部类型"
          style={{ width: 130 }}
          value={kind}
          onChange={setKind}
          options={(["daily", "backfill"] as const).map((value) => ({ value, label: KIND[value] }))}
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
        empty={kind ? "没有符合条件的数据任务" : "暂无数据任务"}
        columns={[
          { title: "业务日期", minWidth: 130, render: (_, b) => <b>{b.biz_date}</b> },
          { title: "类型", width: 120, render: (_, b) => KIND[b.kind] },
          { title: "状态", width: 120, render: (_, b) => <BatchTag status={b.status} /> },
          { title: "进度", width: 110, align: "right", render: (_, b) => `${b.succeeded} / ${b.total}` },
          { title: "开始时间", width: 190, render: (_, b) => dateTime(b.opened_at) },
          { title: "耗时", width: 140, align: "right", render: (_, b) => elapsed(b.opened_at, b.finished_at) },
          {
            title: "操作",
            width: 110,
            render: (_, b) => (
              <RowActions
                items={[
                  { key: "view", label: "查看", primary: true, onClick: () => openBatch(b.batch_uuid) },
                  b.backfill_uuid !== null &&
                    b.status === "running" && {
                      key: "stop",
                      label: "停止",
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
  const broken = sources.data?.data.filter((s) => s.status !== "ok") ?? [];
  return (
    <>
      <ErrorBox error={overview.error} onRetry={() => void overview.refetch()} />
      {late.map((t) => (
        <Alert
          key={t.code}
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={`「${t.title}」${overview.data!.due} 的数据未按时发布（截止时间 ${t.deadline}）`}
        />
      ))}
      {broken.length > 0 && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={broken.map((s) => `业务库「${systemName(systems, s.code)}」${SOURCE[s.status][0]}`).join("；")}
          action={
            <Button size="small" onClick={onSources}>
              查看
            </Button>
          }
        />
      )}
    </>
  );
}

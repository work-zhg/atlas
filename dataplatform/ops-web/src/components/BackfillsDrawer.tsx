"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, NameCell, RowActions, usePaging } from "@atlas/ui";
import { Drawer, Tag } from "antd";

import { t } from "@/i18n";
import { useCan } from "@/lib/api";
import { type Backfill, useBackfills, useTables } from "@/lib/pipeline";

import { useStopBackfill } from "./useStopBackfill";

const STATUS: Record<Backfill["status"], [string, string]> = {
  running: [t("common.running"), "processing"],
  done: [t("common.succeeded"), "success"],
  cancelled: [t("run.stopped"), "default"],
};

export function BackfillsDrawer({ onClose }: { onClose: () => void }) {
  const can = useCan();
  const paging = usePaging();
  const q = useBackfills(paging.page);
  const tables = useTables().data?.data ?? [];
  const stop = useStopBackfill();
  const title = (code: string) => tables.find((t) => t.code === code)?.title ?? code;

  return (
    <Drawer open width={960} title={t("backfill.title")} onClose={onClose}>
      <DataTable<Backfill>
        inset
        rowKey="backfill_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty={t("backfill.none")}
        columns={[
          { title: t("run.bizDate"), width: 200, render: (_, b) => (b.date_from === b.date_to ? b.date_from : t("backfill.range", { from: b.date_from, to: b.date_to })) },
          {
            title: t("table.title"),
            minWidth: 200,
            render: (_, b) => (
              <>
                {b.tasks.map(title).join(t("common.listSeparator"))}
                {b.with_downstream && <div className="ops-sub">{t("backfill.withDownstream")}</div>}
              </>
            ),
          },
          { title: t("common.reason"), minWidth: 160, dataIndex: "reason" },
          { title: t("common.status"), width: 90, render: (_, b) => <Tag color={STATUS[b.status][1]}>{STATUS[b.status][0]}</Tag> },
          { title: t("backfill.submittedBy"), width: 170, render: (_, b) => <NameCell name={b.operator} sub={dateTime(b.created_at)} /> },
          {
            title: t("common.actions"),
            width: 70,
            render: (_, b) =>
              b.status === "running" && (
                <RowActions items={[{ key: "stop", label: t("common.stop"), danger: true, disabled: !can.write, hint: can.hint, onClick: () => stop(b.backfill_uuid) }]} />
              ),
          },
        ]}
      />
    </Drawer>
  );
}

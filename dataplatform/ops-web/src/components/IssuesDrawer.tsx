"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, usePaging } from "@atlas/ui";
import { Drawer, Tag } from "antd";

import { t } from "@/i18n";
import { type PipelineAlert, useAlerts } from "@/lib/pipeline";

const KIND: Record<PipelineAlert["kind"], [string, string]> = {
  late: [t("issue.notPublished"), "error"],
  behind: [t("issue.behind"), "error"],
  stuck: [t("issue.taskFailed"), "error"],
  source: [t("issue.sourceDown"), "error"],
  fluctuation: [t("issue.volume"), "warning"],
  recount: [t("issue.recovered"), "processing"],
};

export function IssuesDrawer({ onOpenBatch, onClose }: { onOpenBatch: (id: string) => void; onClose: () => void }) {
  const paging = usePaging();
  const q = useAlerts(paging.page);
  return (
    <Drawer open width={820} title={t("issue.title")} onClose={onClose}>
      <DataTable<PipelineAlert>
        inset
        rowKey="alert_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty={t("issue.none")}
        columns={[
          { title: t("common.type"), width: 120, render: (_, a) => <Tag color={KIND[a.kind][1]}>{KIND[a.kind][0]}</Tag> },
          { title: t("run.detail"), minWidth: 260, dataIndex: "message" },
          { title: t("run.bizDate"), width: 120, render: (_, a) => a.biz_date ?? "—" },
          { title: t("issue.time"), width: 180, render: (_, a) => dateTime(a.created_at) },
          { title: t("common.actions"), width: 90, render: (_, a) => a.batch_uuid && <a onClick={() => onOpenBatch(a.batch_uuid!)}>{t("issue.viewTask")}</a> },
        ]}
      />
    </Drawer>
  );
}

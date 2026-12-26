"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, usePaging } from "@atlas/ui";
import { Drawer, Tag } from "antd";

import { type PipelineAlert, useAlerts } from "@/lib/pipeline";

const KIND: Record<PipelineAlert["kind"], [string, string]> = {
  late: ["未按时发布", "error"],
  stuck: ["任务失败", "error"],
  source: ["业务库异常", "error"],
  fluctuation: ["数据量波动", "warning"],
  recount: ["数据已更新", "processing"],
};

export function IssuesDrawer({ onOpenBatch, onClose }: { onOpenBatch: (id: string) => void; onClose: () => void }) {
  const paging = usePaging();
  const q = useAlerts(paging.page);
  return (
    <Drawer open width={820} title="异常记录" onClose={onClose}>
      <DataTable<PipelineAlert>
        inset
        rowKey="alert_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="暂无异常记录"
        columns={[
          { title: "类型", width: 120, render: (_, a) => <Tag color={KIND[a.kind][1]}>{KIND[a.kind][0]}</Tag> },
          { title: "详情", minWidth: 260, dataIndex: "message" },
          { title: "业务日期", width: 120, render: (_, a) => a.biz_date ?? "—" },
          { title: "发生时间", width: 180, render: (_, a) => dateTime(a.created_at) },
          { title: "操作", width: 90, render: (_, a) => a.batch_uuid && <a onClick={() => onOpenBatch(a.batch_uuid!)}>查看任务</a> },
        ]}
      />
    </Drawer>
  );
}

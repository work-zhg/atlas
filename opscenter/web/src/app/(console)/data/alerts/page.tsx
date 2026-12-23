"use client";

/** 数据平台 · 告警：晚了、停住了、行数和平时差很多、业务库变了。点一条去看那个批次。 */
import { DataTable, PageHead, usePaging } from "@atlas/ui";
import { Tag } from "antd";
import { useRouter } from "next/navigation";

import { dateTime } from "@/lib/format";
import { useAlerts, type PipelineAlert } from "@/lib/pipeline";

const KIND: Record<PipelineAlert["kind"], [string, string]> = {
  late: ["晚了", "error"],
  stuck: ["停住了", "error"],
  source: ["业务库", "error"],
  fluctuation: ["行数波动", "warning"],
  recount: ["补了漏的", "processing"],
};

export default function AlertsPage() {
  const paging = usePaging();
  const q = useAlerts(paging.page);
  const router = useRouter();
  return (
    <>
      <PageHead title="告警" sub="到点没发布、有任务失败、行数和平时差很多、业务库连不上或者结构变了" />
      <DataTable<PipelineAlert>
        rowKey="alert_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="没有告警"
        columns={[
          { title: "时间", width: 180, render: (_, a) => <span className="ops-muted ops-nw">{dateTime(a.created_at)}</span> },
          { title: "类型", width: 110, render: (_, a) => <Tag color={KIND[a.kind][1]}>{KIND[a.kind][0]}</Tag> },
          { title: "业务日期", width: 120, render: (_, a) => a.biz_date ?? "—" },
          { title: "说明", dataIndex: "message" },
          {
            width: 100,
            render: (_, a) => a.batch_uuid && <a onClick={() => router.push(`/data/runs?batch=${a.batch_uuid}`)}>看批次</a>,
          },
        ]}
      />
    </>
  );
}

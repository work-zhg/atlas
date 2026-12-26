"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, usePaging } from "@atlas/ui";
import { Drawer, Tag } from "antd";

import { levelOf, type QueryRecord, useRecords } from "@/lib/logs";

const conditions = (r: QueryRecord) =>
  [r.request_id && `请求 ID：${r.request_id}`, r.text && `关键词：${r.text}`, r.service && `服务：${r.service}`, r.level && `级别：${levelOf(r.level).label}`].filter((x): x is string => Boolean(x));

export function RecordsDrawer({ onClose }: { onClose: () => void }) {
  const paging = usePaging();
  const q = useRecords(paging.page);
  return (
    <Drawer open width={900} title="查询记录" onClose={onClose}>
      <DataTable<QueryRecord>
        inset
        rowKey="record_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="暂无查询记录"
        columns={[
          { title: "操作人", width: 130, dataIndex: "operator" },
          { title: "查询条件", minWidth: 220, render: (_, r) => <div style={{ wordBreak: "break-all" }}>{conditions(r).join("；") || "全部日志"}</div> },
          {
            title: "日志时间范围",
            width: 180,
            render: (_, r) => (
              <>
                <div>{dateTime(r.range_start)}</div>
                <div>{dateTime(r.range_end)}</div>
              </>
            ),
          },
          { title: "结果", width: 100, render: (_, r) => (r.rows === null ? <Tag color="error">失败</Tag> : `${r.rows} 条`) },
          { title: "查询时间", width: 180, render: (_, r) => dateTime(r.created_at) },
        ]}
      />
    </Drawer>
  );
}

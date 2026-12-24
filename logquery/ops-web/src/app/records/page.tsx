"use client";

/**
 * 日志查询 · 查询记录：日志里有所有企业的事，谁、什么时候、查了什么都记着。
 */
import { dateTime } from "@atlas/ops-ui";
import { DataTable, PageHead, usePaging } from "@atlas/ui";

import { LEVEL, useRecords, type Level, type QueryRecord } from "@/lib/logs";

const wanted = (r: QueryRecord) =>
  [r.request_id && `编号 ${r.request_id}`, r.text && `「${r.text}」`, r.service && `服务 ${r.service}`, r.level && LEVEL[r.level as Level].label].filter(Boolean).join("，") || "全部日志";

export default function RecordsPage() {
  const paging = usePaging();
  const q = useRecords(paging.page);
  return (
    <>
      <PageHead title="查询记录" sub="谁、什么时候、查了什么。日志里有所有企业的事，所以每次查询都记" />
      <DataTable<QueryRecord>
        rowKey="record_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="还没有人查过"
        columns={[
          { title: "时间", width: 180, render: (_, r) => <span className="ops-nw">{dateTime(r.created_at)}</span> },
          { title: "谁", width: 140, dataIndex: "operator" },
          { title: "查了什么", render: (_, r) => <span style={{ wordBreak: "break-all" }}>{wanted(r)}</span> },
          {
            title: "哪段时间的",
            width: 200,
            render: (_, r) => (
              <span className="ops-sub">
                {dateTime(r.range_start)}
                <br />
                {dateTime(r.range_end)}
              </span>
            ),
          },
          { title: "结果", width: 100, render: (_, r) => (r.rows === null ? <span className="ops-muted">没查成</span> : `${r.rows} 行`) },
        ]}
      />
    </>
  );
}

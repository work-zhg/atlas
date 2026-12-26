"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, NameCell, RowActions, usePaging } from "@atlas/ui";
import { Drawer, Tag } from "antd";

import { useCan } from "@/lib/api";
import { type Backfill, useBackfills, useTables } from "@/lib/pipeline";

import { useStopBackfill } from "./useStopBackfill";

const STATUS: Record<Backfill["status"], [string, string]> = {
  running: ["运行中", "processing"],
  done: ["成功", "success"],
  cancelled: ["已停止", "default"],
};

export function BackfillsDrawer({ onClose }: { onClose: () => void }) {
  const can = useCan();
  const paging = usePaging();
  const q = useBackfills(paging.page);
  const tables = useTables().data?.data ?? [];
  const stop = useStopBackfill();
  const title = (code: string) => tables.find((t) => t.code === code)?.title ?? code;

  return (
    <Drawer open width={900} title="补数记录" onClose={onClose}>
      <DataTable<Backfill>
        inset
        rowKey="backfill_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="暂无补数记录"
        columns={[
          { title: "业务日期", width: 200, render: (_, b) => (b.date_from === b.date_to ? b.date_from : `${b.date_from} 至 ${b.date_to}`) },
          {
            title: "数据表",
            minWidth: 200,
            render: (_, b) => (
              <>
                {b.tasks.map(title).join("、")}
                {b.with_downstream && <div className="ops-sub">含下游表</div>}
              </>
            ),
          },
          { title: "原因", minWidth: 160, dataIndex: "reason" },
          { title: "状态", width: 90, render: (_, b) => <Tag color={STATUS[b.status][1]}>{STATUS[b.status][0]}</Tag> },
          { title: "提交人", width: 170, render: (_, b) => <NameCell name={b.operator} sub={dateTime(b.created_at)} /> },
          {
            title: "操作",
            width: 70,
            render: (_, b) =>
              b.status === "running" && (
                <RowActions items={[{ key: "stop", label: "停止", danger: true, disabled: !can.write, hint: can.hint, onClick: () => stop(b.backfill_uuid) }]} />
              ),
          },
        ]}
      />
    </Drawer>
  );
}

"use client";

/**
 * 详情抽屉：这个任务在每个实例上的运行情况，一个实例一行（个数就是副本数，不分页）。
 * 数据跟着列表每 5 秒刷新，不单独请求。
 */
import { DataTable } from "@atlas/ui";
import { Alert, Button, Drawer, type TableColumnType, Typography } from "antd";

import type { JobReplica, JobRow } from "./api";
import { JobName, JobStatus, SYSTEM_HINT, useMono } from "./JobStatus";
import { clock, duration, schedule, upcoming } from "./format";

export interface JobDetailDrawerProps {
  row: JobRow | undefined;
  open: boolean;
  now: number;
  onClose: () => void;
}

export function JobDetailDrawer({ row, open, now, onClose }: JobDetailDrawerProps) {
  const mono = useMono();
  const failing = row?.replicas.filter((r) => r.job.consecutive_failures > 0) ?? [];

  const columns: TableColumnType<JobReplica>[] = [
    {
      title: "实例",
      render: (_, r) => <span style={{ ...mono, fontSize: 12, wordBreak: "break-all" }}>{r.instance}</span>,
    },
    { title: "状态", width: 130, render: (_, r) => <JobStatus job={r.job} now={now} /> },
    {
      title: "下一轮",
      width: 120,
      render: (_, { job }) =>
        job.next_fire_at ? upcoming(job.next_fire_at, now) : job.running ? "这一轮跑完后再排" : "—",
    },
    {
      title: "已运行",
      width: 120,
      render: (_, { job }) => (
        <div>
          {job.runs} 轮
          {job.failures > 0 && (
            <div style={{ fontSize: 12 }}>
              <Typography.Text type="secondary">失败 {job.failures} 轮</Typography.Text>
            </div>
          )}
        </div>
      ),
    },
    {
      title: "最近一轮",
      width: 160,
      render: (_, { job }) =>
        job.last_finished_at ? (
          <div>
            {clock(job.last_finished_at)}
            {job.last_duration_s !== null && (
              <div style={{ fontSize: 12 }}>
                <Typography.Text type="secondary">用时 {duration(job.last_duration_s)}</Typography.Text>
              </div>
            )}
          </div>
        ) : (
          "还没跑完过一轮"
        ),
    },
  ];

  return (
    <Drawer
      open={open}
      width={820}
      onClose={onClose}
      title={
        row && (
          <div>
            <JobName job={row} />
            <div style={{ marginTop: 4, fontWeight: "normal", fontSize: 12 }}>
              <Typography.Text type="secondary">
                <span style={mono}>{row.type}</span> · 每个实例各跑一份 · {schedule(row)}
              </Typography.Text>
            </div>
          </div>
        )
      }
      footer={<Button onClick={onClose}>关闭</Button>}
    >
      {row && (
        <>
          {failing.map(({ instance, job }) => (
            <Alert
              key={instance}
              type="error"
              showIcon
              style={{ marginBottom: 12 }}
              message={
                <span>
                  <span style={mono}>{instance}</span> 最近 {job.consecutive_failures} 轮连续失败
                </span>
              }
              description={
                job.last_error && (
                  <div style={{ ...mono, fontSize: 12, whiteSpace: "pre-wrap", wordBreak: "break-all" }}>{job.last_error}</div>
                )
              }
            />
          ))}
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message={SYSTEM_HINT}
            description="不写执行记录；进程重启后计数清零。"
          />
          <DataTable<JobReplica>
            rowKey="instance"
            inset
            dataSource={row.replicas}
            columns={columns}
          />
        </>
      )}
    </Drawer>
  );
}

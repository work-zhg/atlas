"use client";

/**
 * 定时任务的管理面板（原型 c4-model/infra-platform/ui-jobs.html）：列表 → 点一行打开详情抽屉。
 *
 * ★ 这一版只读、只有实例任务（系统机制）：定义写在代码里，每个实例各跑一份。新建、编辑、暂停、
 *   立即触发、执行历史等集群任务实现后再加。
 * ★ 多副本时一行是一个任务在全部实例上的概况，点开看每个实例的情况。
 *
 * 页面标题、导航由宿主自己画；这里只管面板本身。
 */
import { DataTable, errorText, ListToolbar, RowActions, SearchInput } from "@atlas/ui";
import { Alert, Button, type TableColumnType, Typography } from "antd";
import { useMemo, useState } from "react";

import { byJob, type JobRow, type JobsClient, REFRESH_MS, useJobs } from "./api";
import { JobDetailDrawer } from "./JobDetailDrawer";
import { JobName, JobSummary, useMono } from "./JobStatus";
import { schedule, upcoming, useNow } from "./format";

export type JobsPanelProps = JobsClient;

export function JobsPanel({ endpoint, headers, refresh }: JobsPanelProps) {
  const client = useMemo(() => ({ endpoint, headers, refresh }), [endpoint, headers, refresh]);
  const q = useJobs(client);
  const now = useNow();
  const mono = useMono();
  const [keyword, setKeyword] = useState("");
  const [detail, setDetail] = useState<{ type: string; open: boolean } | null>(null);

  const jobs = useMemo(() => (q.data ? byJob(q.data) : []), [q.data]);
  const rows = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    return kw ? jobs.filter((j) => `${j.type}\n${j.description}`.toLowerCase().includes(kw)) : jobs;
  }, [jobs, keyword]);

  const columns: TableColumnType<JobRow>[] = [
    {
      title: "名称",
      width: "32%",
      render: (_, j) => (
        <div>
          <JobName job={j} />
          {j.description && (
            <div style={{ ...mono, fontSize: 12 }}>
              <Typography.Text type="secondary">{j.type}</Typography.Text>
            </div>
          )}
        </div>
      ),
    },
    {
      title: "触发规则",
      width: "22%",
      render: (_, j) => {
        const next = j.replicas.map((r) => r.job.next_fire_at).filter((t) => t !== null);
        return (
          <div>
            {schedule(j)}
            {next.length > 0 && (
              <div style={{ fontSize: 12 }}>
                <Typography.Text type="secondary">
                  下一轮 {upcoming(next.reduce((a, b) => (Date.parse(a) <= Date.parse(b) ? a : b)), now)}
                </Typography.Text>
              </div>
            )}
          </div>
        );
      },
    },
    { title: "运行份数", width: "12%", render: (_, j) => `${j.replicas.length} 个实例` },
    { title: "状态", width: "18%", render: (_, j) => <JobSummary replicas={j.replicas} now={now} /> },
    {
      title: "操作",
      width: 80,
      render: (_, j) => (
        <RowActions
          items={[{ key: "detail", label: "详情", primary: true, onClick: () => setDetail({ type: j.type, open: true }) }]}
        />
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <ListToolbar
          extra={
            <>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                每 {REFRESH_MS / 1000} 秒自动刷新
              </Typography.Text>
              <Button loading={q.isFetching} onClick={() => void q.refetch()}>
                刷新
              </Button>
            </>
          }
        >
          <SearchInput placeholder="搜索名称或类型" value={keyword} onChange={setKeyword} />
        </ListToolbar>
      </div>

      {q.error ? (
        <Alert type="error" showIcon message="读取定时任务失败" description={errorText(q.error)} />
      ) : (
        <DataTable<JobRow>
          rowKey="type"
          loading={q.isLoading}
          dataSource={rows}
          columns={columns}
          empty={jobs.length === 0 ? "没有定时任务" : "没有符合条件的任务"}
          onOpen={(j) => setDetail({ type: j.type, open: true })}
        />
      )}

      {detail && (
        <JobDetailDrawer
          row={jobs.find((j) => j.type === detail.type)}
          open={detail.open}
          now={now}
          onClose={() => setDetail((d) => d && { ...d, open: false })}
        />
      )}
    </div>
  );
}

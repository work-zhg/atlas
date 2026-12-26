"use client";

import { DataTable, ListToolbar, NameCell, SearchInput } from "@atlas/ui";
import { Select } from "antd";
import { type ReactNode, useMemo, useState } from "react";

import { byJob, type JobRow, useJobs } from "./api";
import { JobDetailDrawer } from "./JobDetailDrawer";
import { isFailing, JobStatus, latestRun } from "./JobStatus";
import { clock, duration, schedule } from "./format";

export interface JobsPanelProps {
  endpoint: string;
  lead?: ReactNode;
}

type State = "ok" | "failing";

export function JobsPanel({ endpoint, lead }: JobsPanelProps) {
  const q = useJobs(endpoint);
  const [keyword, setKeyword] = useState("");
  const [state, setState] = useState<State>();
  const [detail, setDetail] = useState<{ type: string; open: boolean } | null>(null);

  const jobs = useMemo(() => (q.data ? byJob(q.data) : []), [q.data]);
  const rows = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    return jobs.filter((j) => {
      const failing = j.replicas.some((r) => isFailing(r.job));
      return (!state || failing === (state === "failing")) && (!kw || `${j.type}\n${j.description}`.toLowerCase().includes(kw));
    });
  }, [jobs, keyword, state]);

  return (
    <>
      <ListToolbar>
        {lead}
        <SearchInput placeholder="搜索任务" value={keyword} onChange={setKeyword} />
        <Select<State>
          allowClear
          aria-label="状态"
          placeholder="全部状态"
          style={{ width: 120 }}
          value={state}
          onChange={setState}
          options={[
            { value: "ok", label: "正常" },
            { value: "failing", label: "异常" },
          ]}
        />
      </ListToolbar>
      <DataTable<JobRow>
        rowKey="type"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={rows}
        empty={jobs.length === 0 ? "暂无任务" : "没有符合条件的任务"}
        onOpen={(j) => setDetail({ type: j.type, open: true })}
        columns={[
          { title: "任务", minWidth: 240, render: (_, j) => <NameCell name={j.description || j.type} sub={j.description && j.type} mono /> },
          { title: "执行周期", width: 170, render: (_, j) => schedule(j) },
          {
            title: "最近执行",
            width: 160,
            render: (_, j) => {
              const last = latestRun(j.replicas);
              return last ? clock(last.last_finished_at!) : "—";
            },
          },
          {
            title: "耗时",
            width: 110,
            align: "right",
            render: (_, j) => {
              const cost = latestRun(j.replicas)?.last_duration_s;
              return cost == null ? "—" : duration(cost);
            },
          },
          { title: "状态", width: 110, render: (_, j) => <JobStatus jobs={j.replicas.map((r) => r.job)} /> },
        ]}
      />
      {detail && (
        <JobDetailDrawer
          row={jobs.find((j) => j.type === detail.type)}
          open={detail.open}
          onClose={() => setDetail((d) => d && { ...d, open: false })}
        />
      )}
    </>
  );
}

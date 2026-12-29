"use client";

import { DataTable, ListToolbar, NameCell, SearchInput } from "@atlas/ui";
import { Select } from "antd";
import { type ReactNode, useMemo, useState } from "react";

import { t } from "./i18n";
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
        <SearchInput placeholder={t("job.search")} value={keyword} onChange={setKeyword} />
        <Select<State>
          allowClear
          aria-label={t("common.status")}
          placeholder={t("common.allStatuses")}
          style={{ width: 120 }}
          value={state}
          onChange={setState}
          options={[
            { value: "ok", label: t("common.normal") },
            { value: "failing", label: t("common.abnormal") },
          ]}
        />
      </ListToolbar>
      <DataTable<JobRow>
        rowKey="type"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={rows}
        empty={jobs.length === 0 ? t("job.none") : t("job.noMatch")}
        onOpen={(j) => setDetail({ type: j.type, open: true })}
        columns={[
          { title: t("job.name"), minWidth: 240, render: (_, j) => <NameCell name={j.description || j.type} sub={j.description && j.type} mono /> },
          { title: t("job.schedule"), width: 170, render: (_, j) => schedule(j) },
          {
            title: t("job.lastRun"),
            width: 160,
            render: (_, j) => {
              const last = latestRun(j.replicas);
              return last ? clock(last.last_finished_at!) : "—";
            },
          },
          {
            title: t("common.duration"),
            width: 110,
            align: "right",
            render: (_, j) => {
              const cost = latestRun(j.replicas)?.last_duration_s;
              return cost == null ? "—" : duration(cost);
            },
          },
          { title: t("common.status"), width: 110, render: (_, j) => <JobStatus jobs={j.replicas.map((r) => r.job)} /> },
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
